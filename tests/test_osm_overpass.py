import json
import sqlite3
import unittest

from energy_data_br.geo.osm_overpass import build_query, ingest_elements


class OSMOverpassTests(unittest.TestCase):
    def test_bbox_validation_and_query(self):
        query = build_query((-24.0, -47.0, -23.0, -46.0))
        self.assertIn("power", query)
        with self.assertRaises(ValueError):
            build_query((1, 2, 0, 3))

    def test_ingest_is_idempotent_and_unverified(self):
        conn = sqlite3.connect(":memory:")
        elements = [{
            "type": "node", "id": 123, "lat": -23.5, "lon": -46.6,
            "timestamp": "2026-12-01T00:00:00Z",
            "tags": {"power": "substation", "name": "Subestação teste"},
        }]
        first = ingest_elements(conn, elements)
        second = ingest_elements(conn, elements)
        self.assertEqual(first, (1, 1))
        self.assertEqual(second, (1, 1))
        row = conn.execute("SELECT asset_type,verification_status,geometry_json FROM infra_asset").fetchone()
        self.assertEqual(row[0], "substation")
        self.assertEqual(row[1], "UNVERIFIED")
        self.assertEqual(json.loads(row[2])["type"], "Point")
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM infra_asset").fetchone()[0], 1)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM infra_asset_raw").fetchone()[0], 1)
        conn.close()

    def test_non_power_elements_are_ignored(self):
        conn = sqlite3.connect(":memory:")
        result = ingest_elements(conn, [{"type": "node", "id": 1, "lat": 0, "lon": 0, "tags": {"amenity": "cafe"}}])
        self.assertEqual(result, (1, 0))
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM infra_asset").fetchone()[0], 0)
        conn.close()


if __name__ == "__main__":
    unittest.main()
