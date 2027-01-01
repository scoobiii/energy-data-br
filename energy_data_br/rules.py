"""
rules.py — regras de negócio puras (sem I/O), aplicadas linha a linha aos
registros da base MMGD da ANEEL.

Fundamentação regulatória: Lei nº 14.300/2022, REN ANEEL nº 1.000/2021 e
nº 1.059/2023. Detalhes e racional de cada regra: ../../docs/regras_negocio.md

Todas as funções aqui são puras (mesma entrada -> mesma saída, sem rede,
sem banco) para permitir teste unitário direto e reutilização em outros
pipelines (ex: um agente RAG que precise reclassificar dados on-the-fly).

Convenções de saída (códigos minúsculos, sem acento) — mesmas usadas por
``etl/populate_mmgd_fato.py`` ao gravar ``mmgd_fato``:

* fonte:        ``solar`` | ``eolica`` | ``hidraulica`` | ``termica`` | ``outra``
* modalidade:   ``propria_uc`` | ``condominio`` | ``compartilhada`` |
                ``autoconsumo_remoto`` | ``emuc`` | ``nao_informada``
* faixa:        ``microgeracao`` (<=75 kW) | ``minigeracao`` (>75 kW e <= teto)
                | ``geracao`` (> teto) — teto 5 MW, ou 3 MW para hídrica.
"""

from __future__ import annotations

import unicodedata

COLUMN_HINTS: dict[str, list[str]] = {
    "cod_empreendimento": ["codempreendimento"],
    "uf": ["sigufconsumidora", "siguf", "uf"],
    "municipio": ["nommunicipio", "municipio"],
    "cod_ibge": ["codibge", "ibge"],
    "distribuidora": ["nomagentedistribuidor", "distribuidora", "agentedistribuidor"],
    "fonte": ["dscfontegeracao", "nomfontegeracao", "fontegeracao", "dscfonte", "fonte"],
    "potencia_instalada_kw": ["mdapotenciainstaladakw", "potenciainstalada", "potenciakw", "mdapotencia"],
    "data_conexao": ["datconexao", "dataconexao", "datgeracaoconjuntodados"],
    "modalidade": ["sigmodalidadeempreendimento", "nommodalidadeempreendimento", "modalidade"],
    "classe_consumo": ["dscclasseconsumo", "classeconsumo"],
}


def _fold(text: str) -> str:
    """Minúsculas sem acentos: 'Radiação' -> 'radiacao'."""
    n = unicodedata.normalize("NFKD", text)
    n = "".join(c for c in n if not unicodedata.combining(c))
    return n.lower()


def resolve_columns(fields: list[dict]) -> dict[str, str | None]:
    """Mapeia nome real da coluna -> nome canônico.

    Retorna ``{nome_original_da_coluna: nome_canonico}`` para as colunas
    reconhecidas (ex.: ``{'CodEmpreendimento': 'cod_empreendimento', ...}``),
    por correspondência de substring case-insensitive. Não assume nomes
    exatos porque a ANEEL já alterou nomenclatura entre revisões do dataset.
    """
    resolved: dict[str, str | None] = {}
    for canonical, hints in COLUMN_HINTS.items():
        match = None
        for field in fields:
            fid = field["id"]
            lower = fid.lower()
            if any(hint in lower for hint in hints):
                match = fid
                break
        if match is not None:
            resolved[match] = canonical
    return resolved


def parse_potencia(raw) -> float | None:
    """Converte string numérica pt-BR ('1.200,50') ou en-US ('1200.50') para float."""
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    s = str(raw).strip()
    if not s:
        return None
    # heurística: se tem vírgula, assume formato pt-BR (ponto=milhar, vírgula=decimal)
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def norm_fonte(raw: str | None) -> str:
    """Normaliza texto livre de fonte de geração para um código curto."""
    if not raw:
        return ""
    s = _fold(str(raw))
    if any(k in s for k in ["fotovolta", "solar", "ufv"]):
        return "solar"
    if any(k in s for k in ["eolic", "eol"]):
        return "eolica"
    if any(k in s for k in ["hidr", "cgh", "pch"]):
        return "hidraulica"
    if any(k in s for k in ["term", "biogas", "biomassa", "gas natural", "ute"]):
        return "termica"
    return "outra"


def norm_modalidade(raw: str | None) -> str:
    """Normaliza a modalidade do empreendimento conforme REN 1.000/2021, art. 2º."""
    if not raw:
        return "nao_informada"
    s = _fold(str(raw))
    if "remot" in s:
        return "autoconsumo_remoto"
    if "multiplas" in s or "muc" in s:
        return "emuc"
    if "condominio" in s:
        return "condominio"
    if "compartilhad" in s or "cooperativ" in s or "consorcio" in s:
        return "compartilhada"
    if "propria" in s or "local" in s:
        return "propria_uc"
    return "nao_informada"


def faixa_regulatoria(potencia_kw: float | None, fonte_norm: str) -> str:
    """Classifica microgeracao / minigeracao / geracao (Lei 14.300/2022).

    Microgeração: <= 75 kW. Minigeração: > 75 kW até o teto de 5 MW
    (3 MW para fonte hídrica). Acima do teto: geracao.
    """
    if potencia_kw is None or potencia_kw <= 0:
        return "indefinida"
    if potencia_kw <= 75:
        return "microgeracao"
    teto = 3000 if fonte_norm == "hidraulica" else 5000
    if potencia_kw <= teto:
        return "minigeracao"
    return "geracao"


def faixa_potencia_mex(potencia_kw: float | None) -> str:
    """Régua estratégica MEx Energia (não regulatória) para priorização de
    prospecção comercial do barramento 800VDC + BESS. Ver docs/regras_negocio.md.
    """
    if potencia_kw is None or potencia_kw <= 0:
        return ""
    if potencia_kw <= 15:
        return "pequeno"
    if potencia_kw <= 100:
        return "medio"
    if potencia_kw <= 1000:
        return "grande"
    return "muito_grande"


def is_outlier(potencia_kw: float | None, faixa_reg: str) -> int:
    """Sinaliza registros que não devem entrar nas views agregadas (mas
    permanecem auditáveis em mmgd_fato).

    Outlier: potência absurda (>50 MW), potência incompatível com a faixa
    declarada (ex.: 10 MW numa microgeração) ou faixa indefinida por
    potência inválida. ``None`` isolado não é outlier por si só — quem
    classifica com potência inválida já marca a faixa como indefinida.
    """
    if potencia_kw is None:
        return 0
    if potencia_kw <= 0:
        return 0
    if potencia_kw > 50_000:
        return 1
    if faixa_reg == "microgeracao" and potencia_kw > 75:
        return 1
    if faixa_reg == "minigeracao" and potencia_kw > 5000:
        return 1
    if faixa_reg == "indefinida":
        return 1
    return 0


def classify_record(cols: dict, record: dict) -> dict:
    """Aplica todas as regras a um único registro bruto e retorna um dict
    pronto para persistência/agregação.

    ``cols`` é o retorno de :func:`resolve_columns` (nome_real -> canônico).
    Aceita tanto chaves originais (``CodEmpreendimento``) quanto já
    normalizadas (``codempreendimento``), para funcionar com o streaming
    de ``aneel/api_client.iter_records``.
    """
    # Inverte: canônico -> chave presente no registro
    by_canonical: dict[str, str] = {}
    for real_name, canonical in cols.items():
        by_canonical[canonical] = real_name

    def get(canonical: str):
        real = by_canonical.get(canonical)
        if real is not None and real in record:
            return record.get(real)
        # fallback: chave normalizada (minúsculas) presente no registro
        for key in record:
            if key.lower() == canonical or _fold(key).replace(" ", "") == canonical:
                return record.get(key)
        return None

    cod_empreendimento = get("cod_empreendimento")
    uf = get("uf")
    municipio = get("municipio")
    cod_ibge = get("cod_ibge")
    distribuidora = get("distribuidora")
    fonte_bruta = get("fonte")
    potencia_raw = get("potencia_instalada_kw")
    if potencia_raw is None:
        potencia_raw = record.get("potencia_instalada_kw")
    data_conexao = get("data_conexao")
    modalidade_bruta = get("modalidade")
    classe_consumo = get("classe_consumo")

    potencia_kw = parse_potencia(potencia_raw)
    fonte_n = norm_fonte(fonte_bruta)
    modal_n = norm_modalidade(modalidade_bruta)
    faixa_reg = faixa_regulatoria(potencia_kw, fonte_n)
    faixa_mex = faixa_potencia_mex(potencia_kw)
    outlier = is_outlier(potencia_kw, faixa_reg)

    return {
        "cod_empreendimento": cod_empreendimento,
        "uf": uf,
        "municipio": municipio,
        "cod_ibge": cod_ibge,
        "distribuidora": distribuidora,
        "fonte_bruta": fonte_bruta,
        "fonte": fonte_n,
        "fonte_norm": fonte_n,
        "potencia_kw": potencia_kw,
        "potencia_instalada_kw": potencia_kw,
        "data_conexao": data_conexao,
        "modalidade_bruta": modalidade_bruta,
        "modalidade": modal_n,
        "modalidade_norm": modal_n,
        "classe_consumo": classe_consumo,
        "faixa_regulatoria": faixa_reg,
        "faixa_potencia_mex": faixa_mex,
        "is_outlier": outlier,
    }
