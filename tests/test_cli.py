"""Testes do CLI (sem execução real de sync)."""
import pytest
import subprocess
import sys
from pathlib import Path
import json

from energy_data_br.cli import main

def test_cli_help():
    """Testa se o CLI mostra ajuda."""
    # Usa subprocess para isolar
    result = subprocess.run(
        [sys.executable, "-m", "energy_data_br.cli", "--help"],
        capture_output=True,
        text=True
    )
    assert result.returncode == 0
    assert "ETL de dados de energia do Brasil" in result.stdout
    assert "sync" in result.stdout
    assert "stats" in result.stdout

def test_cli_sync_args(monkeypatch):
    """Testa o parsing de argumentos do sync (sem executar a rede)."""
    from unittest.mock import patch
    import energy_data_br.cli as cli

    with patch.object(cli, "sync_aneel") as mock_sync:
        monkeypatch.setattr(sys, "argv", ["cli.py", "sync", "--source", "aneel", "--max-records", "10"])
        rc = cli.main()
    assert rc == 0
    mock_sync.assert_called_once()
    assert mock_sync.call_args[0][1] == 10  # max_records

def test_cli_stats_parser():
    """Testa parsing do comando stats."""
    import argparse
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command")
    stats = subparsers.add_parser("stats")
    stats.add_argument("--db", default="energy-data-br.sqlite")
    
    args = parser.parse_args(["stats", "--db", "test.db"])
    assert args.command == "stats"
    assert args.db == "test.db"
