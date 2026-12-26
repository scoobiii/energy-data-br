"""Testes do CLI sem rede ou escrita em banco real."""
import subprocess
import sys

from energy_data_br import cli


def test_cli_help():
    result = subprocess.run(
        [sys.executable, "-m", "energy_data_br.cli", "--help"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "ETL de dados de energia do Brasil" in result.stdout
    assert "sync" in result.stdout
    assert "stats" in result.stdout


def test_cli_sync_args(monkeypatch):
    calls = []
    monkeypatch.setattr(sys, "argv", [
        "cli.py", "sync", "--source", "aneel", "--max-records", "10",
        "--db", "test.sqlite",
    ])
    monkeypatch.setattr(cli, "sync_aneel", lambda db, limit: calls.append((db, limit)))
    assert cli.main() == 0
    assert calls == [("test.sqlite", 10)]


def test_cli_stats_parser(monkeypatch):
    calls = []
    monkeypatch.setattr(sys, "argv", ["cli.py", "stats", "--db", "test.db"])
    monkeypatch.setattr(cli, "show_stats", lambda db: calls.append(db))
    assert cli.main() == 0
    assert calls == ["test.db"]
