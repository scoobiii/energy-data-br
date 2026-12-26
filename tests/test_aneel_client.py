"""Testes do cliente ANEEL com snapshots ZIP locais e mocks de rede."""
import io
import json
import zipfile
from unittest.mock import MagicMock, patch

from energy_data_br.aneel.api_client import (
    _get_latest_zip_url,
    _download_snapshot,
    iter_records,
    fetch_schema,
    get_all_records,
)

SAMPLE_CSV = """CodEmpreendimento;MdaPotenciaInstaladaKW;SigUF;DscFonteGeracao
GD.AC.001;32,50;AC;Radiação solar
GD.AC.002;2,00;AC;Radiação solar
"""


def make_zip(path):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("test.csv", SAMPLE_CSV)
    return path


@patch("energy_data_br.aneel.api_client.urllib.request.urlopen")
def test_get_latest_zip_url(mock_urlopen):
    response = MagicMock()
    response.read.return_value = json.dumps({
        "success": True,
        "result": {"resources": [
            {"name": "test.csv", "format": "CSV", "url": "https://example.test/test.csv"},
            {"name": "test.zip", "format": "ZIP", "url": "https://example.test/test.zip"},
        ]},
    }).encode()
    mock_urlopen.return_value.__enter__.return_value = response
    assert _get_latest_zip_url() == "https://example.test/test.zip"


def test_fetch_schema_reads_real_csv_header(tmp_path):
    zip_path = make_zip(tmp_path / "schema.zip")
    schema = fetch_schema(zip_path)
    field_ids = [field["id"] for field in schema]
    assert "CodEmpreendimento" in field_ids
    assert "MdaPotenciaInstaladaKW" in field_ids


@patch("energy_data_br.aneel.api_client.urllib.request.urlopen")
def test_download_snapshot(mock_urlopen, tmp_path):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("test.csv", SAMPLE_CSV)
    response = MagicMock()
    response.read.return_value = buffer.getvalue()
    mock_urlopen.return_value.__enter__.return_value = response

    zip_path = _download_snapshot("https://example.test/test.zip", cache_dir=tmp_path)
    assert zip_path.exists()
    assert zip_path.stat().st_size > 0
    with zipfile.ZipFile(zip_path) as archive:
        assert archive.testzip() is None


def test_iter_records_normalizes_fields_and_decimal_comma(tmp_path):
    zip_path = make_zip(tmp_path / "records.zip")
    records = list(iter_records(zip_path))
    assert len(records) == 2
    assert records[0]["codempreendimento"] == "GD.AC.001"
    assert records[0]["mdapotenciainstaladakw"] == "32,50"
    assert records[0]["siguf"] == "AC"
    assert records[0]["potencia_instalada_kw"] == 32.5
    assert "_hash" in records[0]


def test_iter_records_respects_max_records(tmp_path):
    zip_path = make_zip(tmp_path / "limited.zip")
    assert len(list(iter_records(zip_path, max_records=1))) == 1


@patch("energy_data_br.aneel.api_client._download_snapshot")
@patch("energy_data_br.aneel.api_client._get_latest_zip_url")
def test_get_all_records(mock_get_url, mock_download, tmp_path):
    zip_path = make_zip(tmp_path / "all.zip")
    mock_get_url.return_value = "https://example.test/all.zip"
    mock_download.return_value = zip_path
    assert len(list(get_all_records(max_records=2))) == 2
    mock_download.assert_called_once()
