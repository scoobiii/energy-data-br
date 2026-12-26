"""
Cliente ANEEL para ingestão do snapshot ZIP de MMGD.
Preserva compatibilidade com fetch_schema(), iter_records() e get_all_records().
"""
from __future__ import annotations

import csv
import hashlib
import json
import time
import urllib.request
import zipfile
from io import TextIOWrapper
from pathlib import Path
from typing import Iterator

PACKAGE_ID = "relacao-de-empreendimentos-de-geracao-distribuida"
CKAN_BASE = "https://dadosabertos.aneel.gov.br/api/3/action"
CACHE_DIR = Path("cache")
USER_AGENT = "aneel-mmgd-etl/0.3 (+https://mex.eco.br)"


class AneelApiError(RuntimeError):
    """Erro de acesso ou parsing dos dados abertos da ANEEL."""


def _get_latest_zip_url() -> str:
    url = f"{CKAN_BASE}/package_show?id={PACKAGE_ID}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as response:
        data = json.loads(response.read().decode("utf-8"))
    if not data.get("success"):
        raise AneelApiError(f"package_show falhou: {data.get('error')}")
    resources = data.get("result", {}).get("resources", [])
    zips = [
        resource for resource in resources
        if resource.get("url") and (
            str(resource.get("format", "")).upper() == "ZIP"
            or str(resource.get("name", "")).lower().endswith(".zip")
        )
    ]
    if not zips:
        raise AneelApiError("Nenhum resource ZIP encontrado no package")
    return zips[0]["url"]


def _download_snapshot(url: str | None = None, cache_dir: str | Path = CACHE_DIR,
                       retries: int = 3) -> Path:
    if retries < 1:
        raise ValueError("retries deve ser >= 1")
    target_dir = Path(cache_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    zip_path = target_dir / "mmgd.zip"
    download_url = url or _get_latest_zip_url()
    last_error = None
    for attempt in range(retries):
        try:
            request = urllib.request.Request(download_url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=120) as response, zip_path.open("wb") as output:
                output.write(response.read())
            with zipfile.ZipFile(zip_path) as archive:
                bad_member = archive.testzip()
                if bad_member is not None:
                    raise zipfile.BadZipFile(f"membro corrompido: {bad_member}")
                if not any(name.lower().endswith(".csv") for name in archive.namelist()):
                    raise AneelApiError("ZIP não contém CSV")
            return zip_path
        except Exception as exc:
            last_error = exc
            if attempt + 1 < retries:
                time.sleep(min(2 ** attempt, 8))
    raise AneelApiError(f"Download falhou após {retries} tentativas: {last_error}") from last_error


def _csv_name(archive: zipfile.ZipFile) -> str:
    names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
    if not names:
        raise AneelApiError("Nenhum CSV encontrado no ZIP")
    return names[0]


def fetch_schema(zip_path: str | Path | None = None) -> list[dict[str, str]]:
    """Lê o cabeçalho real do CSV contido no snapshot ZIP."""
    path = Path(zip_path) if zip_path is not None else _download_snapshot()
    with zipfile.ZipFile(path) as archive:
        with archive.open(_csv_name(archive)) as raw:
            text = TextIOWrapper(raw, encoding="latin-1", newline="")
            reader = csv.reader(text, delimiter=";")
            try:
                header = next(reader)
            except StopIteration as exc:
                raise AneelApiError("CSV vazio: cabeçalho ausente") from exc
    return [{"id": field.strip().strip('"'), "type": "text"} for field in header if field.strip()]


def _normalize_row(row: dict[str, str]) -> dict:
    normalized = {
        str(key).strip().strip('"').lower(): (value.strip() if isinstance(value, str) else value)
        for key, value in row.items() if key is not None
    }
    potency = normalized.get("mdapotenciainstaladakw")
    if potency not in (None, ""):
        try:
            normalized["potencia_instalada_kw"] = float(str(potency).replace(".", "").replace(",", "."))
        except ValueError:
            normalized["potencia_instalada_kw"] = None
    normalized["_hash"] = hashlib.sha256(
        json.dumps(normalized, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return normalized


def iter_records(zip_path: str | Path | None = None, page_size: int = 5000,
                 max_records: int | None = None, on_page=None) -> Iterator[dict]:
    """Faz streaming do CSV dentro do ZIP, normalizando chaves e potência."""
    if page_size < 1:
        raise ValueError("page_size deve ser >= 1")
    if max_records is not None and max_records < 0:
        raise ValueError("max_records deve ser >= 0")
    path = Path(zip_path) if zip_path is not None else _download_snapshot()
    total = 0
    with zipfile.ZipFile(path) as archive:
        with archive.open(_csv_name(archive)) as raw:
            text = TextIOWrapper(raw, encoding="latin-1", newline="")
            reader = csv.DictReader(text, delimiter=";")
            for row in reader:
                if max_records is not None and total >= max_records:
                    break
                yield _normalize_row(row)
                total += 1
                if on_page and total % page_size == 0:
                    on_page(total, page_size)


def get_all_records(cache_dir: str | Path = CACHE_DIR,
                    max_records: int | None = None):
    """Fluxo completo: descobre URL, baixa snapshot e entrega registros em streaming."""
    zip_path = _download_snapshot(_get_latest_zip_url(), cache_dir=cache_dir)
    yield from iter_records(zip_path=zip_path, max_records=max_records)
