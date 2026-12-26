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
                   "Url": "https://exemplo.ons.org.br/a.zip"}).encode()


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


def test_reconciliacao_fail_depois_pass(url, tmp_path):
    post(url)

    def falha(_):
        raise OSError("indisponivel")

    assert webhook.reconciliar(tmp_path / "out", falha) == {"FAIL": 1}
    assert webhook.reconciliar(tmp_path / "out", lambda _: b"dados") == {"PASS": 1}


def test_bloqueia_url_externa():
    assert not webhook.url_permitida("https://ons.org.br.evil.com/a")
    assert not webhook.url_permitida("http://ons.org.br/a")
    assert webhook.url_permitida("https://sintegre.ons.org.br/a")
