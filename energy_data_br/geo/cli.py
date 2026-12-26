"""CLI entry point for geospatial ingestion."""
import argparse
import sqlite3
from energy_data_br.geo.osm_overpass import sync_osm


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingestão geoespacial de infraestrutura energética")
    sub = parser.add_subparsers(dest="command", required=True)
    osm = sub.add_parser("osm-power", help="Importa linhas e instalações elétricas mapeadas no OSM")
    osm.add_argument("--bbox", required=True, help="south,west,north,east em graus decimais")
    osm.add_argument("--db", default="energy-data-br.sqlite")
    osm.add_argument("--endpoint", default=None)
    osm.add_argument("--timeout", type=int, default=120)
    osm.add_argument("--retries", type=int, default=3)
    args = parser.parse_args()
    try:
        bbox = tuple(float(v.strip()) for v in args.bbox.split(","))
        if len(bbox) != 4:
            raise ValueError("bbox exige quatro valores")
        conn = sqlite3.connect(args.db)
        try:
            result = sync_osm(conn, bbox, endpoint=args.endpoint or "https://overpass-api.de/api/interpreter",
                              timeout=args.timeout, retries=args.retries)
            print(result)
        finally:
            conn.close()
        return 0
    except Exception as exc:
        parser.exit(1, f"FAIL: {exc}\\n")


if __name__ == "__main__":
    raise SystemExit(main())
