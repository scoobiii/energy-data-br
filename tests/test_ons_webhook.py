import base64
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from energy_data_br.ons import webhook
from energy_data_br.server import EnergyAPIHandler

BODY = json.dumps({"Nome": "Modelo GEFS", "DataProduto": "01/12/2026",
                   "Url": "https://www.ons.org.br/AcervoDigitalDocumentosEPublicacoes/SINtegre%20-%20Guia%20Configuracao%20Webhook.pdf"}).encode()


@pytest.fixture
def url(tmp_path, monkeypatch):
    monkeypatch.setenv("ONS_WEBHOOK_DB", str(tmp_path / "w.sqlite"))
    monkeypatch.setenv("ONS_WEBHOOK_USER", "u")
    monkeypatch.setenv("ONS_WEBHOOK_PASSWORD", "p")
    server = ThreadingHTTPServer(("127.0.0.1", 0), EnergyAPIHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/ons/webhook"
    server.shutdown()
    server.server_close()


def post(url, body=BODY, password="p"):
    token = base64.b64encode(f"u:{password}".encode()).decode()
    req = urllib.request.Request(url, body, {"Authorization": "Basic " + token})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def test_recebe_e_nao_duplica(url):
    assert post(url)[1]["nova"] is True
    code, data = post(url)
    assert (code, data["nova"], data["status"]) == (200, False, "UNVERIFIED")


def test_rejeita_senha_errada_e_payload_invalido(url):
    assert post(url, password="x")[0] == 401
    assert post(url, b"[]")[0] == 400
    assert post(url, b"{")[0] == 400


def test_download_real_do_ons(url, tmp_path):
    post(url)
    assert webhook.reconciliar(tmp_path / "out") == {"PASS": 1}
    arquivo = next((tmp_path / "out").iterdir())
    assert arquivo.read_bytes().startswith(b"%PDF")


def test_404_real_do_ons_vira_fail(url, tmp_path):
    post(url, json.dumps({"Nome": "inexistente",
                          "Url": "https://www.ons.org.br/nao-existe-404.zip"}).encode())
    assert webhook.reconciliar(tmp_path / "out") == {"FAIL": 1}
    conn = webhook._connect()
    assert conn.execute("SELECT erro FROM ons_notificacao").fetchone()[0].startswith("HTTPError")
    conn.close()


def test_bloqueia_url_externa():
    assert not webhook.url_permitida("https://ons.org.br.evil.com/a")
    assert not webhook.url_permitida("http://ons.org.br/a")
    assert webhook.url_permitida("https://sintegre.ons.org.br/a")
