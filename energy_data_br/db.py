"""db.py — persistência SQLite com PRAGMAs robustos para FUSE/Android."""
import sqlite3
import json
from pathlib import Path

def schema_sql_text() -> str:
    base_dir = Path(__file__).parent.parent
    schema_path = base_dir / "schema.sql"
    if schema_path.exists():
        return schema_path.read_text(encoding="utf-8")
    return """
-- schema.sql — schema único do energy-data-br (unificado 2027-01-01)
-- Fonte de verdade para db.init_db(). Idempotente.
CREATE TABLE IF NOT EXISTS mmgd_raw (
    row_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_resource_id TEXT NOT NULL,
    ingested_at TEXT NOT NULL DEFAULT (datetime('now')),
    raw_json TEXT NOT NULL,
    hash TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_mmgd_raw_hash ON mmgd_raw(hash);
CREATE TABLE IF NOT EXISTS mmgd_fato (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cod_empreendimento TEXT, siguf TEXT, dscfontegeracao TEXT,
    potencia_instalada_kw REAL, hash TEXT, faixa_regulatoria TEXT,
    modalidade TEXT, data_conexao TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_mmgd_fato_hash ON mmgd_fato(hash);
CREATE INDEX IF NOT EXISTS idx_mmgd_fato_siguf ON mmgd_fato(siguf);
CREATE INDEX IF NOT EXISTS idx_mmgd_fato_fonte ON mmgd_fato(dscfontegeracao);
CREATE TABLE IF NOT EXISTS mmgd_vector_docs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, doc_id TEXT, content TEXT, metadata TEXT, embedding BLOB
);
CREATE TABLE IF NOT EXISTS ons_carga (
    id INTEGER PRIMARY KEY AUTOINCREMENT, tipo TEXT NOT NULL, area TEXT NOT NULL,
    data_json TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_ons_carga_tipo_area ON ons_carga(tipo, area);
CREATE INDEX IF NOT EXISTS idx_ons_carga_area ON ons_carga(area);
CREATE TABLE IF NOT EXISTS siga_fato (
    cod_ceg TEXT, nome_empreendimento TEXT, uf TEXT, tipo_geracao TEXT,
    fase_usina TEXT, fonte_combustivel TEXT, potencia_outorgada_kw REAL,
    potencia_fiscalizada_kw REAL, garantia_fisica_kw REAL, lat REAL, lon REAL,
    data_entrada_operacao TEXT, proprietario TEXT, municipios TEXT, hash TEXT UNIQUE
);
CREATE INDEX IF NOT EXISTS idx_siga_uf ON siga_fato(uf);
CREATE INDEX IF NOT EXISTS idx_siga_tipo ON siga_fato(tipo_geracao);
CREATE TABLE IF NOT EXISTS dessem_detalhe (
    id INTEGER PRIMARY KEY, din_programacaodia TEXT, num_patamar INTEGER,
    cod_subsistema TEXT, val_demanda REAL, val_ger_hidraulica REAL,
    val_ger_pch REAL, val_ger_termica REAL, val_ger_pct REAL,
    val_ger_eolica REAL, val_ger_fotovoltaica REAL, val_ger_mmgd REAL,
    val_cons_elevatoria REAL, hash TEXT UNIQUE, fonte_arquivo TEXT
);
CREATE INDEX IF NOT EXISTS idx_dessem_data ON dessem_detalhe(din_programacaodia);
CREATE TABLE IF NOT EXISTS growth_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT NOT NULL UNIQUE,
    mmgd_ativos INTEGER, mmgd_potencia_kw REAL, siga_ativos INTEGER,
    siga_potencia_kw REAL, ons_carga_media_mw REAL, total_registros INTEGER,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_growth_log_data ON growth_log(data);
CREATE TABLE IF NOT EXISTS treemap_cache (
    siguf TEXT, dscfontegeracao TEXT, potencia_total_kw REAL,
    empreendimentos INTEGER, atualizado_em TEXT DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (siguf, dscfontegeracao)
);
CREATE TABLE IF NOT EXISTS mmgd_meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS ons_balanco_subsistema (
    id INTEGER PRIMARY KEY AUTOINCREMENT, cod_subsistema TEXT, din_instante TEXT,
    nome_arquivo TEXT, val_ger_hidraulica REAL, val_ger_termica REAL,
    val_ger_eolica REAL, val_ger_fotovoltaica REAL, val_ger_mmgd REAL,
    val_carga REAL, raw_json TEXT, ingested_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_balanco_sub ON ons_balanco_subsistema(cod_subsistema, din_instante);
CREATE TABLE IF NOT EXISTS ons_capacidade_geracao (
    id INTEGER PRIMARY KEY AUTOINCREMENT, cod_subsistema TEXT, nom_usina TEXT,
    cod_tipo_geracao TEXT, nom_tipo_geracao TEXT, val_capacidade_mw REAL,
    raw_json TEXT, ingested_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_capacidade_sub ON ons_capacidade_geracao(cod_subsistema);
CREATE TABLE IF NOT EXISTS ons_ear_diario (
    id INTEGER PRIMARY KEY AUTOINCREMENT, cod_subsistema TEXT, din_referencia TEXT,
    val_ear_percent REAL, val_earmwh REAL, raw_json TEXT,
    ingested_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_ear_sub ON ons_ear_diario(cod_subsistema, din_referencia);
CREATE TABLE IF NOT EXISTS ons_reservatorios (
    id INTEGER PRIMARY KEY AUTOINCREMENT, cod_subsistema TEXT, nom_reservatorio TEXT,
    din_referencia TEXT, val_volume_percent REAL, val_nivel_m REAL,
    raw_json TEXT, ingested_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_reserv_sub ON ons_reservatorios(cod_subsistema, din_referencia);
CREATE TABLE IF NOT EXISTS ons_ckan_catalogo (
    id INTEGER PRIMARY KEY AUTOINCREMENT, dataset_id TEXT UNIQUE, nome TEXT,
    titulo TEXT, notas TEXT, num_resources INTEGER, atualizado_em TEXT,
    raw_json TEXT, ingested_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS sync_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, fonte TEXT NOT NULL, status TEXT NOT NULL,
    registros INTEGER DEFAULT 0, detalhe TEXT,
    iniciado_em TEXT DEFAULT CURRENT_TIMESTAMP, concluido_em TEXT
);
CREATE TABLE IF NOT EXISTS medicao_iot (
    id INTEGER PRIMARY KEY AUTOINCREMENT, cliente_id INTEGER NOT NULL,
    timestamp TEXT NOT NULL, geracao_kw REAL, consumo_kw REAL, bateria_soc REAL,
    raw_json TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_medicao_cliente ON medicao_iot(cliente_id, timestamp);
CREATE TABLE IF NOT EXISTS credito_excedente (
    id INTEGER PRIMARY KEY AUTOINCREMENT, cliente_id INTEGER NOT NULL,
    saldo_kwh REAL, valor_unitario_rs REAL, data_vencimento TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS token_transacao (
    id INTEGER PRIMARY KEY AUTOINCREMENT, credito_id INTEGER, cliente_id INTEGER,
    quantidade_kwh REAL, valor_rs REAL, valor_token REAL, tx_blockchain TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE VIEW IF NOT EXISTS vw_totais_uf AS
SELECT siguf AS uf, COUNT(*) AS qtd_empreendimentos,
       ROUND(SUM(potencia_instalada_kw)/1000.0,3) AS potencia_total_mw
FROM mmgd_fato WHERE siguf IS NOT NULL AND siguf != '' GROUP BY siguf;
CREATE VIEW IF NOT EXISTS vw_totais_fonte AS
SELECT dscfontegeracao AS fonte_norm, COUNT(*) AS qtd_empreendimentos,
       ROUND(SUM(potencia_instalada_kw)/1000.0,3) AS potencia_total_mw
FROM mmgd_fato WHERE dscfontegeracao IS NOT NULL AND dscfontegeracao != '' GROUP BY dscfontegeracao;
CREATE VIEW IF NOT EXISTS vw_totais_uf_fonte AS
SELECT siguf AS uf, dscfontegeracao AS fonte_norm, COUNT(*) AS qtd_empreendimentos,
       ROUND(SUM(potencia_instalada_kw)/1000.0,3) AS potencia_total_mw
FROM mmgd_fato
WHERE siguf IS NOT NULL AND siguf != '' AND dscfontegeracao IS NOT NULL AND dscfontegeracao != ''
GROUP BY siguf, dscfontegeracao;
    """

def connect(db_path: str | Path) -> sqlite3.Connection:
    """Conecta com PRAGMAs robustos para FUSE/Android."""
    conn = sqlite3.connect(str(db_path), timeout=60.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    
    # PRAGMAs críticos para performance e concorrência
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")        # ← NÃO FULL
    conn.execute("PRAGMA busy_timeout=30000")        # ← AGUARDA 30s
    conn.execute("PRAGMA cache_size=-64000")         # 64MB cache
    conn.execute("PRAGMA temp_store=MEMORY")         # temp em RAM
    conn.execute("PRAGMA mmap_size=268435456")       # 256MB mmap
    
    return conn

def init_db(conn: sqlite3.Connection) -> None:
    """Inicializa banco com schema.sql."""
    conn.executescript(schema_sql_text())

def insert_records(conn: sqlite3.Connection, resource_id: str, records: list[dict], cols: dict) -> int:
    cursor = conn.cursor()
    count = 0
    for rec in records:
        cursor.execute(
            "INSERT OR IGNORE INTO mmgd_raw (source_resource_id, raw_json, hash) VALUES (?, ?, ?)",
            (resource_id, json.dumps(rec, ensure_ascii=False), rec.get('_hash', ''))
        )
        count += 1
    conn.commit()
    return count
