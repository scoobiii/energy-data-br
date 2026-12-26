import json
import sqlite3
import unittest

from energy_data_br.geo.epe_arcgis import ingest_features


class EPEArcGISTests(unittest.TestCase):
    def test_ingest_producer_with_sirgas_point(self):
        conn = sqlite3.connect(":memory:")
        features = [{
            "attributes": {"OBJECTID": 7, "Nome": "Usina Teste", "UF": "SP",
                           "Cidade": "Paulínia", "Situacao": "Operando",
                           "Cpanhm3d": 100.0, "Cphidrm3d": 80.0},
            "geometry": {"x": -47.15, "y": -22.75},
        }]
        self.assertEqual(ingest_features(conn, features), 1)
        row = conn.execute("SELECT asset_type,name,source_class,verification_status,geometry_json,tags_json FROM infra_asset").fetchone()
        self.assertEqual(row[0], "ethanol_producer")
        self.assertEqual(row[1], "Usina Teste")
        self.assertEqual(row[2], "official")
        self.assertEqual(row[3], "UNVERIFIED")
        self.assertEqual(json.loads(row[4])["coordinates"], [-47.15, -22.75])
        self.assertEqual(json.loads(row[5])["Cpanhm3d"], 100.0)
        conn.close()

    def test_duplicate_is_upserted(self):
        conn = sqlite3.connect(":memory:")
        feature = {"attributes": {"OBJECTID": 8, "Nome": "Usina A"},
                   "geometry": {"x": -47.0, "y": -22.0}}
        ingest_features(conn, [feature])
        feature["attributes"]["Nome"] = "Usina A Atualizada"
        ingest_features(conn, [feature])
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM infra_asset").fetchone()[0], 1)
        self.assertEqual(conn.execute("SELECT name FROM infra_asset").fetchone()[0], "Usina A Atualizada")
        conn.close()


if __name__ == "__main__":
    unittest.main()
