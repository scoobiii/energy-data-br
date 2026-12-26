"""
rules.py — regras de negócio puras (sem I/O), aplicadas linha a linha aos
registros da base MMGD da ANEEL.

Fundamentação regulatória: Lei nº 14.300/2022, REN ANEEL nº 1.000/2021 e
nº 1.059/2023. Detalhes e racional de cada regra: ../../docs/regras_negocio.md
"""
from __future__ import annotations

COLUMN_HINTS: dict[str, list[str]] = {
    "uf": ["sigufconsumidora", "siguf", "uf"],
    "municipio": ["nommunicipio", "municipio"],
    "cod_ibge": ["codibge", "ibge"],
    "distribuidora": ["nomagentedistribuidor", "distribuidora", "agentedistribuidor"],
    "fonte": ["nomfontegeracao", "fontegeracao", "dscfonte", "fonte"],
    "potencia_kw": ["mdapotenciainstaladakw", "potenciainstalada", "potenciakw", "mdapotencia"],
    "data_conexao": ["datconexao", "dataconexao", "datgeracaoconjuntodados"],
    "modalidade": ["nommodalidadeempreendimento", "modalidade"],
    "classe_consumo": ["dscclasseconsumo", "classeconsumo"],
}


def resolve_columns(fields: list[dict]) -> dict[str, str | None]:
    """Mapeia nomes canônicos para IDs reais de coluna, por substring."""
    field_ids = [f["id"] for f in fields]
    lower_map = {f.lower(): f for f in field_ids}
    resolved: dict[str, str | None] = {}
    for canonical, hints in COLUMN_HINTS.items():
        resolved[canonical] = next(
            (orig for hint in hints for lower, orig in lower_map.items() if hint in lower),
            None,
        )
    return resolved


def parse_potencia(raw) -> float | None:
    """Converte string numérica pt-BR ('1.200,50') ou en-US ('1200.50') para float."""
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    value = str(raw).strip()
    if not value:
        return None
    if "," in value:
        value = value.replace(".", "").replace(",", ".")
    try:
        return float(value)
    except ValueError:
        return None


def norm_fonte(raw: str | None) -> str:
    """Normaliza fonte de geração para código curto."""
    if not raw:
        return "OUTRA"
    value = raw.lower()
    if any(k in value for k in ["fotovolta", "solar", "ufv"]):
        return "UFV"
    if any(k in value for k in ["eólic", "eolic", "eol"]):
        return "EOL"
    if any(k in value for k in ["hidr", "cgh", "pch"]):
        return "CGH"
    if any(k in value for k in ["term", "biogás", "biogas", "biomassa", "gás natural", "gas natural", "ute"]):
        return "UTE"
    return "OUTRA"


def norm_modalidade(raw: str | None) -> str:
    """Normaliza modalidade conforme REN ANEEL 1.000/2021, art. 2º."""
    if not raw:
        return "INDEFINIDA"
    value = raw.lower()
    if "remot" in value:
        return "AUTOCONSUMO_REMOTO"
    if any(k in value for k in ["compartilhad", "cooperativ", "consórcio", "consorcio"]):
        return "GERACAO_COMPARTILHADA"
    if "múltiplas" in value or "multiplas" in value or "muc" in value:
        return "EMUC" if "empreend" in value else "MUC"
    if any(k in value for k in ["própria", "propria", "local"]):
        return "GERACAO_PROPRIA"
    return "INDEFINIDA"


def faixa_regulatoria(potencia_kw: float | None, fonte_norm: str) -> str:
    """Classifica micro/mini GD; valores acima do teto MMGD ficam INDEFINIDA."""
    if potencia_kw is None or potencia_kw <= 0:
        return "INDEFINIDA"
    if potencia_kw <= 75:
        return "MICROGERACAO"
    # O teto padrão é 5 MW; hidrelétricas entre 3 e 5 MW permanecem
    # classificadas, mas são marcadas como outlier para revisão manual.
    return "MINIGERACAO" if potencia_kw <= 5000 else "INDEFINIDA"


def faixa_potencia_mex(potencia_kw: float | None) -> str:
    """Régua estratégica MEx; não é classificação regulatória."""
    if potencia_kw is None or potencia_kw <= 0:
        return "INDEFINIDA"
    if potencia_kw <= 15:
        return "RESIDENCIAL"
    if potencia_kw <= 75:
        return "COMERCIAL_PEQUENO"
    if potencia_kw <= 1000:
        return "MINIGERACAO_ALVO"
    if potencia_kw <= 5000:
        return "INDUSTRIAL_ALVO"
    return "GRANDE_CARGA"


def is_outlier(
    potencia_kw: float | None, faixa_reg: str, fonte_norm: str | None = None
) -> int:
    """Marca dados inválidos, >50 MW ou hídricos acima de 3 MW para revisão."""
    if potencia_kw is None or potencia_kw <= 0:
        return 1
    if potencia_kw > 50_000 or faixa_reg == "INDEFINIDA":
        return 1
    if fonte_norm == "CGH" and faixa_reg == "MINIGERACAO" and potencia_kw > 3000:
        return 1
    return 0


def classify_record(cols: dict, record: dict) -> dict:
    """Classifica um registro bruto e retorna campos canônicos para persistência."""
    def value(canonical):
        column = cols.get(canonical)
        return record.get(column) if column else None

    uf = value("uf")
    municipio = value("municipio")
    cod_ibge = value("cod_ibge")
    distribuidora = value("distribuidora")
    fonte_bruta = value("fonte")
    potencia_kw = parse_potencia(value("potencia_kw"))
    data_conexao = value("data_conexao")
    modalidade_bruta = value("modalidade")
    classe_consumo = value("classe_consumo")

    fonte_n = norm_fonte(fonte_bruta)
    modal_n = norm_modalidade(modalidade_bruta)
    faixa_reg = faixa_regulatoria(potencia_kw, fonte_n)
    return {
        "uf": uf,
        "municipio": municipio,
        "cod_ibge": cod_ibge,
        "distribuidora": distribuidora,
        "fonte_bruta": fonte_bruta,
        "fonte_norm": fonte_n,
        "potencia_kw": potencia_kw,
        "data_conexao": data_conexao,
        "modalidade_bruta": modalidade_bruta,
        "modalidade_norm": modal_n,
        "classe_consumo": classe_consumo,
        "faixa_regulatoria": faixa_reg,
        "faixa_potencia_mex": faixa_potencia_mex(potencia_kw),
        "is_outlier": is_outlier(potencia_kw, faixa_reg, fonte_n),
    }
