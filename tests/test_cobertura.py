"""Testes da cobertura ONS (balanço, capacidade, EAR, reservatórios, CKAN) e predição."""
import json
import sqlite3

import pytest

from energy_data_br.db import connect, init_db
from energy_data_br.ons import cobertura


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "cobertura.db")
    init_db(c)
    cobertura.init_cobertura_schema(c)
    yield c
    c.close()


CSV_BALANCO = (
    "cod_subsistema;din_instante;val_gerhidraulica;val_gertermica;val_gereolica;"
    "val_gerfotovoltaica;val_germmgd;val_carga\n"
    "S;2026-01-01 10:00;5000,5;1000,0;800,0;600,0;200,0;7000,0\n"
    "NE;2026-01-01 10:00;2000,0;300,0;1500,0;900,0;100,0;4000,0\n"
)

CSV_EAR = (
    "cod_subsistema;din_referencia;val_ear_percent;val_earmwh\n"
    "S;2026-01-01;55,5;12345,6\n"
    "NE;2026-01-01;40,0;5000,0\n"
)


@pytest.mark.integration
def test_sync_balanco_e_leitura(conn):
    """Rede real: baixa BALANCO_ENERGIA_SUBSISTEMA_2026.csv do S3 do ONS."""
    n = cobertura.sync_dataset(conn, "balanco")
    assert n > 1000
    atual = cobertura.balanco_atual(conn)
    assert atual["fonte"].startswith("energy-data-br")
    assert {r["cod_subsistema"] for r in atual["subsistemas"]} >= {"S", "NE"}
    s = [r for r in atual["subsistemas"] if r["cod_subsistema"] == "S"][0]
    assert s["val_ger_hidraulica"] is not None


@pytest.mark.integration
def test_sync_ear_e_hidrologia(conn):
    assert cobertura.sync_dataset(conn, "ear") > 100
    hid = cobertura.hidrologia(conn)
    assert len(hid["ear"]) >= 4


def test_sync_dataset_desconhecido(conn):
    with pytest.raises(ValueError):
        cobertura.sync_dataset(conn, "inexistente")


def test_schema_unificado_tem_todas_as_tabelas(tmp_path):
    c = connect(tmp_path / "schema.db")
    init_db(c)
    tables = {
        r[0]
        for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    views = {
        r[0]
        for r in c.execute("SELECT name FROM sqlite_master WHERE type='view'")
    }
    c.close()
    for esperado in [
        "mmgd_raw", "mmgd_fato", "ons_carga", "siga_fato", "dessem_detalhe",
        "treemap_cache", "growth_log", "medicao_iot", "credito_excedente",
        "ons_balanco_subsistema", "ons_capacidade_geracao", "ons_ear_diario",
        "ons_reservatorios", "ons_ckan_catalogo", "sync_runs",
    ]:
        assert esperado in tables, f"tabela faltando: {esperado}"
    assert {"vw_totais_uf", "vw_totais_fonte", "vw_totais_uf_fonte"} <= views


def test_predicao_sem_dados_retorna_erro_controlado(tmp_path):
    from energy_data_br import predicao

    db = tmp_path / "vazio.db"
    c = connect(db)
    init_db(c)
    c.close()
    r = predicao.prever_carga("S", 7, db_path=db)
    assert "erro" in r and r["serie"] == []
    r2 = predicao.prever_mmgd("MG", 12, db_path=db)
    assert "erro" in r2 and r2["serie"] == []


def test_predicao_carga_com_dados(tmp_path):
    from energy_data_br import predicao

    db = tmp_path / "carga.db"
    c = connect(db)
    init_db(c)
    for i, dia in enumerate(["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04"]):
        c.execute(
            "INSERT INTO ons_carga (tipo, area, data_json) VALUES (?,?,?)",
            (
                "verificada",
                "S",
                json.dumps(
                    {"din_referenciautc": dia, "val_cargaglobal": 1000.0 + i * 100}
                ),
            ),
        )
    c.commit()
    c.close()
    r = predicao.prever_carga("S", 3, db_path=db)
    assert "erro" not in r
    assert len(r["serie"]) == 3
    assert r["serie"][0]["carga_prevista_mw"] > 1000.0


CSV_BALANCO_REAL = (
    "id_subsistema;nom_subsistema;din_instante;val_gerhidraulica;val_gertermica;"
    "val_gereolica;val_gersolar;val_carga;val_intercambio\n"
    "N  ;NORTE;2026-01-01 00:00:00;11587.046;1864.907;263.019;0.0;7622.606;6094.172\n"
    "NE ;NORDESTE;2026-01-01 00:00:00;2958.865;577.183;10067.167;0.0;12887.229;714.68\n"
)


@pytest.mark.integration
def test_sync_balanco_header_real(conn):
    """Header real do S3 do ONS: id_subsistema/val_gersolar (sem mmgd)."""
    n = cobertura.sync_dataset(conn, "balanco")
    assert n > 1000
    atual = cobertura.balanco_atual(conn)
    subs = {r["cod_subsistema"]: r for r in atual["subsistemas"]}
    assert subs["N"]["val_ger_hidraulica"] > 0
    assert subs["NE"]["val_ger_eolica"] > 0


CSV_CAPACIDADE = (
    "id_subsistema;nom_usina;nom_tipousina;val_potenciaefetiva\n"
    "NE;UFV Alfa;FOTOVOLTAICA;1200,5\n"
    "NE;EOL Beta;EOLICA;800,0\n"
    "SE;UFV Gama;FOTOVOLTAICA;300,25\n"
)

CSV_RESERVATORIOS = (
    "id_subsistema;nom_reservatorio;dat_entrada;val_volutiltot\n"
    "N;RES Alfa;2026-01-01;55,5\n"
    "S;RES Beta;2026-01-01;70,0\n"
)


@pytest.mark.integration
def test_sync_capacidade_e_por_tipo(conn):
    assert cobertura.sync_dataset(conn, "capacidade") > 1000
    por_tipo = {(r["cod_subsistema"], r["tipo"]): r for r in cobertura.capacidade_por_tipo(conn)}
    assert any(tipo == "FOTOVOLTAICA" for _, tipo in por_tipo)
    assert por_tipo[("NE", "FOTOVOLTAICA")]["capacidade_mw"] > 0


@pytest.mark.integration
def test_sync_reservatorios_e_hidrologia_agregada(conn):
    assert cobertura.sync_dataset(conn, "reservatorios") > 100
    hid = cobertura.hidrologia(conn)
    res = {r["cod_subsistema"]: r for r in hid["reservatorios"]}
    assert res["N"]["reservatorios"] >= 1


@pytest.mark.integration
def test_sync_all_isola_falha_de_um_dataset(conn):
    """Rede real: os 4 datasets sincronizam; falha isolada fica registrada em sync_runs."""
    resultado = cobertura.sync_all_cobertura(conn)
    assert resultado["balanco"] > 1000
    assert resultado["ear"] > 100
    assert resultado["capacidade"] > 1000
    assert resultado["reservatorios"] > 100
    runs = conn.execute(
        "SELECT COUNT(*) FROM sync_runs WHERE fonte LIKE 'ons:%' AND status='ok'"
    ).fetchone()[0]
    assert runs >= 4


def test_helpers_csv_puros():
    rows = cobertura._rows_from_csv("a;b\n1;2\n\n3;4\n")
    assert rows == [{"a": "1", "b": "2"}, {"a": "3", "b": "4"}]
    assert cobertura._f({"x": "1,5"}, "x") == 1.5
    assert cobertura._f({"x": "abc"}, "x") is None
    assert cobertura._f({}, "x") is None
    assert cobertura._s({"x": "  v "}, "x") == "v"
    assert cobertura._s({}, "x") == ""


def test_predicao_mmgd_com_dados(tmp_path):
    from energy_data_br import predicao

    db = tmp_path / "mmgd.db"
    c = connect(db)
    init_db(c)
    # prever_mmgd agrega SUM(potencia_instalada_kw) por mes de data_conexao, filtrando siguf
    registros = [
        ("2026-01-05", 100.0), ("2026-01-20", 50.0),
        ("2026-02-10", 200.0),
        ("2026-03-15", 300.0),
        ("2026-03-28", 100.0),
    ]
    for i, (data_conexao, kw) in enumerate(registros):
        c.execute(
            "INSERT INTO mmgd_fato (siguf, dscfontegeracao, potencia_instalada_kw, hash, data_conexao) VALUES (?,?,?,?,?)",
            ("MG", "Solar Fotovoltaica", kw, f"hash-{i}", data_conexao),
        )
    c.commit()
    c.close()
    r = predicao.prever_mmgd("MG", 2, db_path=db)
    assert "erro" not in r
    assert r["ultimo_mes_base"] == "2026-03"
    assert len(r["serie"]) == 2
    assert r["serie"][0]["mes"] == "2026-04"
    assert r["serie"][0]["potencia_acumulada_prevista_kw"] > 0
