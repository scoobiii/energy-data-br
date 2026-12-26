"""Configuração comum para todos os testes."""
import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from energy_data_br.db import init_db, connect


@pytest.fixture
def temp_db():
    """Banco SQLite em memória com o mesmo row_factory da conexão de produção."""
    conn = connect(":memory:")
    init_db(conn)
    yield conn
    conn.close()


@pytest.fixture
def sample_aneel_record():
    return {
        "CodEmpreendimento": "GD.TEST.001",
        "SigUF": "SP",
        "DscFonteGeracao": "Radiação solar",
        "MdaPotenciaInstaladaKW": "32,50",
        "_hash": "abc123",
    }


@pytest.fixture
def sample_ons_record():
    return {
        "cod_areacarga": "S",
        "dat_referencia": "2026-07-10",
        "val_cargaglobal": 12238.3,
        "val_cargammgd": 0.0,
        "_fonte": "verificada",
        "_area": "S",
    }
