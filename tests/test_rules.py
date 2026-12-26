"""Testes das regras de negócio (contrato documentado, sem I/O)."""
from energy_data_br import rules


def test_parse_potencia():
    assert rules.parse_potencia("32,50") == 32.5
    assert rules.parse_potencia("1.200,50") == 1200.5
    assert rules.parse_potencia("2.00") == 2.0
    assert rules.parse_potencia("") is None
    assert rules.parse_potencia(None) is None


def test_norm_fonte():
    assert rules.norm_fonte("Radiação solar") == "UFV"
    assert rules.norm_fonte("Eólica") == "EOL"
    assert rules.norm_fonte("CGH") == "CGH"
    assert rules.norm_fonte(None) == "OUTRA"


def test_norm_modalidade():
    assert rules.norm_modalidade("Geracao na propria UC") == "GERACAO_PROPRIA"
    assert rules.norm_modalidade("Autoconsumo remoto") == "AUTOCONSUMO_REMOTO"
    assert rules.norm_modalidade("Condominio") == "INDEFINIDA"
    assert rules.norm_modalidade(None) == "INDEFINIDA"


def test_faixa_regulatoria():
    assert rules.faixa_regulatoria(5.0, "UFV") == "MICROGERACAO"
    assert rules.faixa_regulatoria(75.0, "UFV") == "MICROGERACAO"
    assert rules.faixa_regulatoria(100.0, "UFV") == "MINIGERACAO"
    assert rules.faixa_regulatoria(5000.0, "UFV") == "MINIGERACAO"
    assert rules.faixa_regulatoria(3000.0, "CGH") == "MINIGERACAO"
    assert rules.faixa_regulatoria(3000.01, "CGH") == "MINIGERACAO"
    assert rules.faixa_regulatoria(10000.0, "UFV") == "INDEFINIDA"
    assert rules.faixa_regulatoria(None, "UFV") == "INDEFINIDA"


def test_faixa_potencia_mex():
    assert rules.faixa_potencia_mex(5.0) == "RESIDENCIAL"
    assert rules.faixa_potencia_mex(100.0) == "MINIGERACAO_ALVO"
    assert rules.faixa_potencia_mex(1000.0) == "MINIGERACAO_ALVO"
    assert rules.faixa_potencia_mex(2000.0) == "INDUSTRIAL_ALVO"
    assert rules.faixa_potencia_mex(6000.0) == "GRANDE_CARGA"
    assert rules.faixa_potencia_mex(None) == "INDEFINIDA"


def test_is_outlier():
    assert rules.is_outlier(10.0, "MICROGERACAO") == 0
    assert rules.is_outlier(60000.0, "INDEFINIDA") == 1
    assert rules.is_outlier(None, "INDEFINIDA") == 1
    assert rules.is_outlier(3500.0, "MINIGERACAO", "CGH") == 1
    assert rules.is_outlier(3500.0, "MINIGERACAO", "UFV") == 0


def test_resolve_columns():
    fields = [
        {"id": "CodEmpreendimento", "type": "text"},
        {"id": "MdaPotenciaInstaladaKW", "type": "text"},
        {"id": "SigUF", "type": "text"},
        {"id": "DscFonteGeracao", "type": "text"},
    ]
    mapping = rules.resolve_columns(fields)
    assert mapping["uf"] == "SigUF"
    assert mapping["potencia_kw"] == "MdaPotenciaInstaladaKW"
    assert mapping["fonte"] == "DscFonteGeracao"
    assert mapping["cod_ibge"] is None


def test_classify_record():
    fields = [
        {"id": "CodEmpreendimento"},
        {"id": "MdaPotenciaInstaladaKW"},
        {"id": "SigUF"},
        {"id": "DscFonteGeracao"},
    ]
    record = {
        "CodEmpreendimento": "GD.TEST.001",
        "MdaPotenciaInstaladaKW": "32,50",
        "SigUF": "SP",
        "DscFonteGeracao": "Radiação solar",
    }
    classified = rules.classify_record(rules.resolve_columns(fields), record)
    assert classified["uf"] == "SP"
    assert classified["potencia_kw"] == 32.5
    assert classified["fonte_norm"] == "UFV"
    assert classified["faixa_regulatoria"] == "MICROGERACAO"
    assert classified["is_outlier"] == 0

    hydro_record = dict(record, DscFonteGeracao="CGH", MdaPotenciaInstaladaKW="3500")
    hydro = rules.classify_record(rules.resolve_columns(fields), hydro_record)
    assert hydro["faixa_regulatoria"] == "MINIGERACAO"
    assert hydro["is_outlier"] == 1
