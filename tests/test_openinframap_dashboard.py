"""Contract tests for the OpenInfraMap dashboard integration."""
from pathlib import Path


DASHBOARD = Path(__file__).resolve().parents[1] / "web" / "dashboard.html"
DOCS = Path(__file__).resolve().parents[1] / "docs" / "openinframap.md"


def test_dashboard_loads_maplibre_and_openinframap_map():
    html = DASHBOARD.read_text(encoding="utf-8")
    assert "maplibre-gl@4.7.1" in html
    assert 'id="infra-map"' in html
    assert "https://openinframap.org/map/petroleum/{z}/{x}/{y}.pbf" in html
    assert "https://openinframap.org/map/other_pipeline/{z}/{x}/{y}.pbf" in html
    assert "https://openinframap.org/map/power/{z}/{x}/{y}.pbf" in html


def test_dashboard_uses_expected_vector_source_layers_and_controls():
    html = DASHBOARD.read_text(encoding="utf-8")
    for source_layer in ("petroleum_pipeline", "other_pipeline", "power_line"):
        assert f"'source-layer': '{source_layer}'" in html
    for control in ("petroleum", "other", "power"):
        assert f'data-infra-layer="{control}"' in html
    assert "setLayoutProperty" in html


def test_dashboard_discloses_data_limitations_and_attribution():
    html = DASHBOARD.read_text(encoding="utf-8")
    assert "OpenInfraMap" in html
    assert "OpenStreetMap" in html
    assert "não identifica automaticamente etanol" in html
    assert "Não representa cadastro oficial completo" in html


def test_openinframap_documentation_separates_osm_from_official_evidence():
    docs = DOCS.read_text(encoding="utf-8")
    assert "não prova transporte de etanol" in docs
    assert "Projetos planejados" in docs
    assert "ODbL" in docs
