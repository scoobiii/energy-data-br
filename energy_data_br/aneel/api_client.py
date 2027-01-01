"""
api_client.py — ingestão ANEEL via ZIP snapshot (datastore_search morto, ver Sprint 0).
Nomes de função mantidos (fetch_schema, iter_records) para compatibilidade com cli.py existente.
"""
from __future__ import annotations

import csv
import hashlib
import json
import time
import urllib.error
import urllib.request
import zipfile
from io import TextIOWrapper
from pathlib import Path
from typing import Any, Dict, Iterator

PACKAGE_ID = "relacao-de-empreendimentos-de-geracao-distribuida"
CKAN_BASE = "https://dadosabertos.aneel.gov.br/api/3/action"
CACHE_DIR = Path("cache")
USER_AGENT = "aneel-mmgd-etl/0.2 (+https://mex.eco.br)"


class AneelApiError(RuntimeError):
    pass


def _norm_key(name: str) -> str:
    """Normaliza nome de coluna: minúsculas, sem espaços/acentos/pontuação."""
    import unicodedata

    n = unicodedata.normalize("NFKD", name)
    n = "".join(c for c in n if not unicodedata.combining(c))
    return "".join(c for c in n.lower() if c.isalnum())


def _parse_float_ptbr(raw) -> float | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    s = str(raw).strip()
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _get_latest_zip_url() -> str:
    url = f"{CKAN_BASE}/package_show?id={PACKAGE_ID}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if not data.get("success"):
        raise AneelApiError(f"package_show falhou: {data.get('error')}")
    resources = data["result"]["resources"]
    zips = [
        r
        for r in resources
        if (r.get("name") or "").lower().endswith(".zip")
        or (r.get("format") or "").upper() == "ZIP"
    ]
    if not zips:
        raise AneelApiError("Nenhum resource .zip encontrado no package")
    return zips[0]["url"]


def get_latest_resource() -> Dict[str, Any]:
    """Obtém o resource ZIP mais recente via package_show."""
    url = f"{CKAN_BASE}/package_show?id={PACKAGE_ID}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as response:
        data = json.loads(response.read().decode("utf-8"))

    if not data.get("success"):
        raise AneelApiError(f"package_show falhou: {data.get('error')}")

    zip_resources = [
        r
        for r in data["result"]["resources"]
        if (r.get("format") or "").upper() == "ZIP" and r.get("url")
    ]
    if not zip_resources:
        raise AneelApiError("Nenhum resource ZIP encontrado")

    return zip_resources[0]


def _download_snapshot(url: str, retries: int = 3, cache_dir: Path | None = None) -> Path:
    cache = Path(cache_dir) if cache_dir is not None else CACHE_DIR
    cache.mkdir(parents=True, exist_ok=True)
    zip_path = cache / "mmgd.zip"
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            urllib.request.urlretrieve(url, zip_path)
            with zipfile.ZipFile(zip_path) as zf:
                if zf.testzip() is not None:
                    raise zipfile.BadZipFile("ZIP corrompido")
            return zip_path
        except Exception as e:  # noqa: BLE001 - retry em qualquer falha de rede/zip
            last_err = e
            if attempt < retries:
                time.sleep(2**attempt)
    raise AneelApiError(f"Download falhou após {retries} tentativas: {last_err}")


def _resolve_zip(zip_path=None) -> Path:
    if zip_path is None:
        return _download_snapshot(_get_latest_zip_url())
    return Path(zip_path)


def fetch_schema(zip_path=None) -> list[dict]:
    """Introspecção real do CSV: lê o header do ZIP, sem hardcode de campo."""
    zp = _resolve_zip(zip_path)
    with zipfile.ZipFile(zp) as zf:
        csv_name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
        with zf.open(csv_name) as raw:
            header = TextIOWrapper(raw, encoding="latin-1").readline()
    fields = header.strip().split(";")
    return [{"id": f.strip('"'), "type": "text"} for f in fields]


def iter_records(
    zip_path=None,
    page_size: int = 5000,
    max_records: int | None = None,
    on_page=None,
) -> Iterator[dict]:
    """Streaming real do CSV dentro do ZIP.

    Cada registro é yieldado com chaves normalizadas (minúsculas, sem
    acento/pontuação — ex.: ``CodEmpreendimento`` -> ``codempreendimento``),
    o campo derivado ``potencia_instalada_kw`` (float, a partir de
    ``MdaPotenciaInstaladaKW``) e ``_hash`` (sha256 do registro original).
    """
    zp = _resolve_zip(zip_path)
    total = 0
    with zipfile.ZipFile(zp) as zf:
        csv_name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
        with zf.open(csv_name) as raw:
            text = TextIOWrapper(raw, encoding="latin-1")
            reader = csv.DictReader(text, delimiter=";")
            for row in reader:
                rec_hash = hashlib.sha256(
                    json.dumps(row, sort_keys=True, ensure_ascii=False).encode("utf-8")
                ).hexdigest()
                normalized: dict[str, Any] = {}
                for key, value in row.items():
                    if key is None:
                        continue
                    normalized[_norm_key(key)] = value
                if "mdapotenciainstaladakw" in normalized:
                    normalized["potencia_instalada_kw"] = _parse_float_ptbr(
                        normalized.get("mdapotenciainstaladakw")
                    )
                normalized["_hash"] = rec_hash
                yield normalized
                total += 1
                if on_page and total % page_size == 0:
                    on_page(total, page_size)
                if max_records is not None and total >= max_records:
                    return


def get_all_records(cache_dir: Path = Path("cache"), max_records: int | None = None):
    """Fluxo completo: download → parse → streaming."""
    url = _get_latest_zip_url()
    zip_path = _download_snapshot(url, cache_dir=cache_dir)
    yield from iter_records(zip_path=zip_path, max_records=max_records)
