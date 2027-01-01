"""
predicao.py — previsões simples (tendência linear) sobre o SQLite local.

Usado por ``server.py`` nos endpoints ``/predicao/carga`` e ``/predicao/mmgd``.
Sem dependências externas: lê as séries já sincronizadas (``ons_carga`` e
``mmgd_fato``) e projeta por regressão linear sobre os pontos mensais/diários.

Se não houver dados suficientes, retorna ``{"erro": ..., "serie": []}`` em vez
de explodir — o servidor trata como resposta normal.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = Path("energy-data-br.sqlite")


def _connect(db_path: str | Path = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def _regressao_linear(xs: list[float], ys: list[float]) -> tuple[float, float]:
    """Retorna (intercepto, coeficiente angular)."""
    n = len(xs)
    if n == 0:
        return 0.0, 0.0
    mx = sum(xs) / n
    my = sum(ys) / n
    den = sum((x - mx) ** 2 for x in xs)
    if den == 0:
        return my, 0.0
    coef = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den
    return my - coef * mx, coef


def prever_carga(area: str = "S", dias: int = 7, db_path: str | Path = DB_PATH) -> dict:
    """Projeta a carga global (MW) da área por ``dias`` dias (tendência linear
    sobre a média diária dos últimos 30 dias sincronizados)."""
    dias = max(1, min(int(dias), 90))
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT substr(json_extract(data_json, '$.din_referenciautc'), 1, 10) AS dia,
                   AVG(json_extract(data_json, '$.val_cargaglobal')) AS media
            FROM ons_carga
            WHERE area = ?
            GROUP BY dia
            ORDER BY dia DESC
            LIMIT 30
            """
        , (area,)).fetchall()
    except sqlite3.OperationalError:
        rows = []
    finally:
        conn.close()

    if len(rows) < 3:
        return {"erro": "séries insuficientes em ons_carga para prever", "area": area, "serie": []}

    rows = list(reversed(rows))
    xs = list(range(len(rows)))
    ys = [float(r["media"] or 0) for r in rows]
    intercepto, coef = _regressao_linear(xs, ys)
    ultimo_dia = datetime.strptime(rows[-1]["dia"], "%Y-%m-%d")

    serie = []
    for i in range(1, dias + 1):
        data = ultimo_dia + timedelta(days=i)
        serie.append({
            "data": data.strftime("%Y-%m-%d"),
            "carga_prevista_mw": round(intercepto + coef * (len(rows) - 1 + i), 2),
        })
    return {
        "area": area,
        "metodo": "tendencia_linear_media_diaria_30d",
        "coeficiente_mw_dia": round(coef, 3),
        "ultimo_dia_base": rows[-1]["dia"],
        "serie": serie,
    }


def prever_mmgd(uf: str = "MG", meses: int = 12, db_path: str | Path = DB_PATH) -> dict:
    """Projeta a potência acumulada de MMGD (kW) da UF por ``meses`` meses
    (tendência linear sobre o acumulado mensal por data de conexão)."""
    meses = max(1, min(int(meses), 60))
    uf = (uf or "").upper()
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT substr(data_conexao, 1, 7) AS mes,
                   SUM(potencia_instalada_kw) AS total_kw
            FROM mmgd_fato
            WHERE siguf = ? AND data_conexao IS NOT NULL AND data_conexao != ''
            GROUP BY mes
            ORDER BY mes
            """
        , (uf,)).fetchall()
    except sqlite3.OperationalError:
        rows = []
    finally:
        conn.close()

    if len(rows) < 3:
        return {"erro": "séries insuficientes em mmgd_fato para prever", "uf": uf, "serie": []}

    # Acumulado
    acumulado = []
    s = 0.0
    for r in rows:
        s += float(r["total_kw"] or 0)
        acumulado.append(s)

    xs = list(range(len(rows)))
    intercepto, coef = _regressao_linear(xs, acumulado)
    ultimo_mes = datetime.strptime(rows[-1]["mes"] + "-01", "%Y-%m-%d")

    serie = []
    for i in range(1, meses + 1):
        # soma de meses i
        y = ultimo_mes.year + (ultimo_mes.month - 1 + i) // 12
        m = (ultimo_mes.month - 1 + i) % 12 + 1
        serie.append({
            "mes": f"{y:04d}-{m:02d}",
            "potencia_acumulada_prevista_kw": round(max(intercepto + coef * (len(rows) - 1 + i), 0.0), 2),
        })
    return {
        "uf": uf,
        "metodo": "tendencia_linear_acumulado_mensal",
        "crescimento_kw_mes": round(coef, 2),
        "ultimo_mes_base": rows[-1]["mes"],
        "serie": serie,
    }
