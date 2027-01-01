"""
cobertura.py — lacunas do energy-data-br em relação ao InfraEnergia.

O InfraEnergia consome hoje, direto do ONS:

* ``/api/ons/energia-agora``  → balanço de energia por subsistema (CSV S3)
* ``/api/ons/hidrologia``     → EAR diário + reservatórios (CSV S3)
* capacidade de geração       → ``CAPACIDADE_GERACAO.csv`` (S3)
* ``/api/ons/ckan/packages``  → catálogo CKAN ``dados.ons.org.br``

Este módulo baixa esses CSVs do open-data S3 do ONS, grava em tabelas
próprias no SQLite e expõe helpers de leitura. É a "corrida atrás" do que
faltava: com isto, o InfraEnergia pode passar a consumir séries históricas
tratadas daqui em vez de baixar CSV a cada requisição (o tempo real
continua direto, como fallback).

Tabelas criadas (idempotente):
  ons_balanco_subsistema, ons_capacidade_geracao, ons_ear_diario,
  ons_reservatorios, ons_ckan_catalogo, sync_runs (auditoria de sync)
"""
from __future__ import annotations

import csv
import io
import json
import sqlite3
import urllib.parse
import urllib.request
from pathlib import Path

S3_BASE = "https://ons-aws-prod-opendata.s3.amazonaws.com/dataset"
CKAN_BASE = "https://dados.ons.org.br/api/3/action"
USER_AGENT = "energy-data-br/0.2 (+https://mex.eco.br)"

# Datasets S3 usados pelo InfraEnergia (mesmos caminhos públicos).
DATASETS = {
    "balanco": "balanco_energia_subsistema_ho/BALANCO_ENERGIA_SUBSISTEMA_2026.csv",
    "capacidade": "capacidade-geracao/CAPACIDADE_GERACAO.csv",
    "ear": "ear_subsistema_di/EAR_DIARIO_SUBSISTEMA_2026.csv",
    "reservatorios": "reservatorio/RESERVATORIOS.csv",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS ons_balanco_subsistema (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cod_subsistema TEXT, din_instante TEXT, nome_arquivo TEXT,
    val_ger_hidraulica REAL, val_ger_termica REAL, val_ger_eolica REAL,
    val_ger_fotovoltaica REAL, val_ger_mmgd REAL, val_carga REAL,
    raw_json TEXT, ingested_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_balanco_sub ON ons_balanco_subsistema(cod_subsistema, din_instante);
CREATE TABLE IF NOT EXISTS ons_capacidade_geracao (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cod_subsistema TEXT, nom_usina TEXT, cod_tipo_geracao TEXT,
    nom_tipo_geracao TEXT, val_capacidade_mw REAL,
    raw_json TEXT, ingested_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_capacidade_sub ON ons_capacidade_geracao(cod_subsistema);
CREATE TABLE IF NOT EXISTS ons_ear_diario (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cod_subsistema TEXT, din_referencia TEXT, val_ear_percent REAL,
    val_earmwh REAL, raw_json TEXT, ingested_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_ear_sub ON ons_ear_diario(cod_subsistema, din_referencia);
CREATE TABLE IF NOT EXISTS ons_reservatorios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cod_subsistema TEXT, nom_reservatorio TEXT, din_referencia TEXT,
    val_volume_percent REAL, val_nivel_m REAL,
    raw_json TEXT, ingested_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_reserv_sub ON ons_reservatorios(cod_subsistema, din_referencia);
CREATE TABLE IF NOT EXISTS ons_ckan_catalogo (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dataset_id TEXT UNIQUE, nome TEXT, titulo TEXT, notas TEXT,
    num_resources INTEGER, atualizado_em TEXT,
    raw_json TEXT, ingested_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS sync_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fonte TEXT NOT NULL, status TEXT NOT NULL, registros INTEGER DEFAULT 0,
    detalhe TEXT, iniciado_em TEXT DEFAULT CURRENT_TIMESTAMP,
    concluido_em TEXT
);
"""


def init_cobertura_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def _log_run(conn: sqlite3.Connection, fonte: str, status: str, registros: int = 0, detalhe: str = "") -> None:
    conn.execute(
        "INSERT INTO sync_runs (fonte, status, registros, detalhe, concluido_em) "
        "VALUES (?, ?, ?, ?, datetime('now'))",
        (fonte, status, registros, detalhe[:500]),
    )
    conn.commit()


def _download_csv_text(url: str, timeout: int = 120) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/csv"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8-sig", errors="replace")


def _rows_from_csv(text: str) -> list[dict]:
    # ONS S3: separador ';' na maioria dos datasets; DictReader com sniff simples.
    sample = text[:2048]
    delim = ";" if sample.count(";") >= sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    return [dict(r) for r in reader if any((v or "").strip() for v in r.values() if v is not None)]


def _f(row: dict, *keys: str) -> float | None:
    for k in keys:
        v = row.get(k)
        if v is None or (isinstance(v, str) and not v.strip()):
            continue
        try:
            return float(str(v).replace(",", "."))
        except ValueError:
            continue
    return None


def _s(row: dict, *keys: str) -> str:
    for k in keys:
        v = row.get(k)
        if v is not None and str(v).strip():
            return str(v).strip()
    return ""


def sync_dataset(conn: sqlite3.Connection, nome: str, url: str | None = None) -> int:
    """Baixa um dataset S3 do ONS e grava na tabela correspondente. Retorna nº de linhas."""
    init_cobertura_schema(conn)
    path = url or DATASETS.get(nome)
    if not path:
        raise ValueError(f"dataset desconhecido: {nome} (use {sorted(DATASETS)})")
    full_url = path if path.startswith("http") else f"{S3_BASE}/{path}"
    text = _download_csv_text(full_url)
    rows = _rows_from_csv(text)
    cur = conn.cursor()

    if nome == "balanco":
        cur.execute("DELETE FROM ons_balanco_subsistema")
        cur.executemany(
            "INSERT INTO ons_balanco_subsistema (cod_subsistema, din_instante, nome_arquivo, "
            "val_ger_hidraulica, val_ger_termica, val_ger_eolica, val_ger_fotovoltaica, "
            "val_ger_mmgd, val_carga, raw_json) VALUES (?,?,?,?,?,?,?,?,?,?)",
            [
                (
                    _s(r, "id_subsistema", "cod_subsistema", "CodSubsistema", "subsistema"),
                    _s(r, "din_instante", "DinInstante", "din_referencia", "data"),
                    Path(full_url).name,
                    _f(r, "val_gerhidraulica", "val_ger_hidraulica"),
                    _f(r, "val_gertermica", "val_ger_termica"),
                    _f(r, "val_gereolica", "val_ger_eolica"),
                    _f(r, "val_gersolar", "val_gerfotovoltaica", "val_ger_fotovoltaica"),
                    _f(r, "val_germmgd", "val_ger_mmgd"),
                    _f(r, "val_carga", "val_cargaglobal"),
                    json.dumps(r, ensure_ascii=False),
                )
                for r in rows
            ],
        )
    elif nome == "capacidade":
        cur.execute("DELETE FROM ons_capacidade_geracao")
        cur.executemany(
            "INSERT INTO ons_capacidade_geracao (cod_subsistema, nom_usina, cod_tipo_geracao, "
            "nom_tipo_geracao, val_capacidade_mw, raw_json) VALUES (?,?,?,?,?,?)",
            [
                (
                    _s(r, "id_subsistema", "cod_subsistema", "CodSubsistema"),
                    _s(r, "nom_usina", "NomUsina", "nome_usina"),
                    _s(r, "nom_tipousina", "cod_tipogeracao", "cod_tipo_geracao"),
                    _s(r, "nom_tipousina", "nom_tipogeracao", "nom_tipo_geracao"),
                    _f(r, "val_potenciaefetiva", "val_capacidade_mw", "capacidade_mw", "mda_potencia_outorgada_kw"),
                    json.dumps(r, ensure_ascii=False),
                )
                for r in rows
            ],
        )
    elif nome == "ear":
        cur.execute("DELETE FROM ons_ear_diario")
        cur.executemany(
            "INSERT INTO ons_ear_diario (cod_subsistema, din_referencia, val_ear_percent, val_earmwh, raw_json) "
            "VALUES (?,?,?,?,?)",
            [
                (
                    _s(r, "id_subsistema", "cod_subsistema", "CodSubsistema"),
                    _s(r, "ear_data", "din_referencia", "DinReferencia", "data"),
                    _f(r, "ear_verif_subsistema_percentual", "val_ear_percent", "val_ear", "ear_percentual"),
                    _f(r, "ear_verif_subsistema_mwmes", "val_earmwh", "ear_mwh"),
                    json.dumps(r, ensure_ascii=False),
                )
                for r in rows
            ],
        )
    elif nome == "reservatorios":
        cur.execute("DELETE FROM ons_reservatorios")
        cur.executemany(
            "INSERT INTO ons_reservatorios (cod_subsistema, nom_reservatorio, din_referencia, "
            "val_volume_percent, val_nivel_m, raw_json) VALUES (?,?,?,?,?,?)",
            [
                (
                    _s(r, "id_subsistema", "cod_subsistema", "CodSubsistema"),
                    _s(r, "nom_reservatorio", "NomReservatorio", "reservatorio"),
                    _s(r, "dat_entrada", "din_referencia", "DinReferencia", "data"),
                    _f(r, "val_volutiltot", "val_volume_percent", "volume_percent", "val_volumeutil_percent"),
                    _f(r, "val_nivel_m", "nivel_m"),
                    json.dumps(r, ensure_ascii=False),
                )
                for r in rows
            ],
        )
    else:  # pragma: no cover
        raise ValueError(f"dataset sem tabela mapeada: {nome}")

    conn.commit()
    _log_run(conn, f"ons:{nome}", "ok", len(rows), full_url)
    return len(rows)


def sync_all_cobertura(conn: sqlite3.Connection) -> dict[str, int]:
    """Sincroniza os 4 datasets S3. Falha de um não derruba os demais."""
    init_cobertura_schema(conn)
    resultado: dict[str, int] = {}
    for nome in DATASETS:
        try:
            resultado[nome] = sync_dataset(conn, nome)
        except Exception as exc:  # noqa: BLE001
            _log_run(conn, f"ons:{nome}", "erro", 0, str(exc))
            resultado[nome] = -1
    return resultado


def sync_ckan_catalogo(conn: sqlite3.Connection, q: str = "", rows: int = 100) -> int:
    """Grava o catálogo de datasets do CKAN do ONS (o que o InfraEnergia
    expõe em /api/ons/ckan/packages)."""
    init_cobertura_schema(conn)
    qs = urllib.parse.urlencode({"q": q, "rows": min(rows, 1000)})
    url = f"{CKAN_BASE}/package_search?{qs}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if not data.get("success"):
        raise RuntimeError(f"CKAN package_search falhou: {data.get('error')}")
    results = data["result"]["results"]
    cur = conn.cursor()
    for pkg in results:
        cur.execute(
            "INSERT OR REPLACE INTO ons_ckan_catalogo "
            "(dataset_id, nome, titulo, notas, num_resources, atualizado_em, raw_json) "
            "VALUES (?,?,?,?,?,?,?)",
            (
                pkg.get("id", ""),
                pkg.get("name", ""),
                pkg.get("title", ""),
                (pkg.get("notes") or "")[:2000],
                len(pkg.get("resources") or []),
                pkg.get("metadata_modified", ""),
                json.dumps(pkg, ensure_ascii=False),
            ),
        )
    conn.commit()
    _log_run(conn, "ons:ckan_catalogo", "ok", len(results), url)
    return len(results)


# ---------------- leituras (para server.py / InfraEnergia) ----------------

def balanco_atual(conn: sqlite3.Connection) -> dict:
    """Último balanço por subsistema — equivalente local de /api/ons/energia-agora."""
    init_cobertura_schema(conn)
    rows = conn.execute(
        """
        SELECT cod_subsistema, din_instante, val_ger_hidraulica, val_ger_termica,
               val_ger_eolica, val_ger_fotovoltaica, val_ger_mmgd, val_carga
        FROM ons_balanco_subsistema
        WHERE din_instante = (SELECT MAX(din_instante) FROM ons_balanco_subsistema)
        ORDER BY cod_subsistema
        """
    ).fetchall()
    return {
        "fonte": "energy-data-br/ons_balanco_subsistema",
        "subsistemas": [dict(r) for r in rows],
    }


def capacidade_por_tipo(conn: sqlite3.Connection) -> list[dict]:
    init_cobertura_schema(conn)
    rows = conn.execute(
        """
        SELECT cod_subsistema, nom_tipo_geracao AS tipo,
               SUM(val_capacidade_mw) AS capacidade_mw, COUNT(*) AS usinas
        FROM ons_capacidade_geracao
        GROUP BY cod_subsistema, nom_tipo_geracao
        ORDER BY cod_subsistema, capacidade_mw DESC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def hidrologia(conn: sqlite3.Connection) -> dict:
    """EAR + reservatórios — equivalente local de /api/ons/hidrologia."""
    init_cobertura_schema(conn)
    ear = conn.execute(
        """
        SELECT cod_subsistema, din_referencia, val_ear_percent, val_earmwh
        FROM ons_ear_diario
        WHERE din_referencia = (SELECT MAX(din_referencia) FROM ons_ear_diario)
        ORDER BY cod_subsistema
        """
    ).fetchall()
    res = conn.execute(
        """
        -- RESERVATORIOS.csv é cadastro estático (dat_entrada por reservatório):
        -- agrega todos, sem filtrar pela data máxima.
        SELECT cod_subsistema, COUNT(*) AS reservatorios,
               AVG(val_volume_percent) AS volume_medio_percent
        FROM ons_reservatorios
        GROUP BY cod_subsistema
        ORDER BY cod_subsistema
        """
    ).fetchall()
    return {
        "fonte": "energy-data-br/ons_ear_diario+ons_reservatorios",
        "ear": [dict(r) for r in ear],
        "reservatorios": [dict(r) for r in res],
    }
