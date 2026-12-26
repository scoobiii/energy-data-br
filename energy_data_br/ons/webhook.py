"""Receptor de notificações de produto do ONS.

Payload conforme o "Guia para configuração de webhook no SINtegre".
Estados: UNVERIFIED (recebido, não baixado), PASS (baixado, com sha256),
FAIL (download rejeitado ou com erro).

Reprocessar: python -m energy_data_br.ons.webhook
"""
import base64
import hashlib
import hmac
import json
import os
import sqlite3
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

MAX_BODY = 64 * 1024
MAX_FILE = 200 * 1024 * 1024


def _db_path():
    return os.getenv("ONS_WEBHOOK_DB", "ons-webhook.sqlite")


def _connect():
    conn = sqlite3.connect(_db_path(), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE IF NOT EXISTS ons_notificacao (
        id TEXT PRIMARY KEY, recebido_em TEXT NOT NULL, nome TEXT NOT NULL,
        data_produto TEXT, url TEXT NOT NULL, payload TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'UNVERIFIED',
        sha256 TEXT, arquivo TEXT, erro TEXT)""")
    return conn


def autorizado(header):
    """Basic Auth. Sem credencial configurada, rejeita tudo."""
    user = os.getenv("ONS_WEBHOOK_USER")
    password = os.getenv("ONS_WEBHOOK_PASSWORD")
    if not user or not password or not header:
        return False
    expected = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()
    return hmac.compare_digest(header.encode(), expected.encode())


def registrar(body):
    """Persiste a notificação. Retorna (id, nova). ValueError se inválida."""
    data = json.loads(body)
    if not isinstance(data, dict):
        raise ValueError("payload deve ser um objeto JSON")
    nome, url = data.get("Nome"), data.get("Url")
    if not isinstance(nome, str) or not isinstance(url, str) or not nome or not url:
        raise ValueError("campos obrigatórios: Nome, Url")
    data_produto = str(data.get("DataProduto", ""))
    key = hashlib.sha256(json.dumps([nome, data_produto, url]).encode()).hexdigest()
    conn = _connect()
    try:
        with conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO ons_notificacao "
                "(id, recebido_em, nome, data_produto, url, payload) VALUES (?,?,?,?,?,?)",
                (key, datetime.now(timezone.utc).isoformat(), nome, data_produto,
                 url, json.dumps(data, ensure_ascii=False)))
        return key, cur.rowcount == 1
    finally:
        conn.close()


def url_permitida(url):
    p = urllib.parse.urlparse(url)
    host = p.hostname or ""
    return p.scheme == "https" and (host == "ons.org.br" or host.endswith(".ons.org.br"))


def _baixar(url):
    if not url_permitida(url):
        raise ValueError("URL fora de *.ons.org.br")
    with urllib.request.urlopen(url, timeout=60) as resp:
        if not url_permitida(resp.geturl()):
            raise ValueError("redirecionamento fora de *.ons.org.br")
        content = resp.read(MAX_FILE + 1)
    if not content or len(content) > MAX_FILE:
        raise ValueError("arquivo vazio ou acima do limite")
    return content


def reconciliar(destino="ons-produtos", baixar=_baixar):
    """Baixa tudo que não está PASS. Retorna contagem por status."""
    Path(destino).mkdir(parents=True, exist_ok=True)
    conn = _connect()
    try:
        rows = conn.execute("SELECT id, url FROM ons_notificacao WHERE status != 'PASS'").fetchall()
        for row in rows:
            try:
                content = baixar(row["url"])
                arquivo = Path(destino) / row["id"]
                arquivo.write_bytes(content)
                result = ("PASS", hashlib.sha256(content).hexdigest(), str(arquivo), None)
            except Exception as e:
                result = ("FAIL", None, None, f"{type(e).__name__}: {e}")
            with conn:
                conn.execute("UPDATE ons_notificacao SET status=?, sha256=?, arquivo=?, erro=? "
                             "WHERE id=?", (*result, row["id"]))
        return dict(conn.execute(
            "SELECT status, COUNT(*) FROM ons_notificacao GROUP BY status").fetchall())
    finally:
        conn.close()


if __name__ == "__main__":
    resumo = reconciliar()
    print(json.dumps(resumo))
    raise SystemExit(1 if resumo.get("FAIL") or resumo.get("UNVERIFIED") else 0)
