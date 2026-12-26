"""CLI entry point for geospatial ingestion."""
import argparse
import sqlite3
from energy_data_br.geo.osm_overpass import sync_osm
from energy_data_br.geo.epe_arcgis import sync_epe_ethanol_plants


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingestão geoespacial de infraestrutura energética")
    sub = parser.add_subparsers(dest="command", required=True)

    osm = sub.add_parser("osm-power", help="Importa linhas e instalações elétricas mapeadas no OSM")
    osm.add_argument("--bbox", required=True, help="south,west,north,east em graus decimais")
    osm.add_argument("--db", default="energy-data-br.sqlite")
    osm.add_argument("--endpoint", default=None)
    osm.add_argument("--timeout", type=int, default=120)
    osm.add_argument("--retries", type=int, default=3)

    epe = sub.add_parser("epe-ethanol-plants", help="Importa produtores de etanol da camada oficial EPE")
    epe.add_argument("--db", default="energy-data-br.sqlite")
    epe.add_argument("--layer-url", default=None)
    epe.add_argument("--page-size", type=int, default=1000)
    epe.add_argument("--timeout", type=int, default=60)
    epe.add_argument("--retries", type=int, default=3)

    args = parser.parse_args()
    conn = sqlite3.connect(args.db)
    try:
        if args.command == "osm-power":
            bbox = tuple(float(v.strip()) for v in args.bbox.split(","))
            if len(bbox) != 4:
                raise ValueError("bbox exige quatro valores")
            result = sync_osm(conn, bbox, endpoint=args.endpoint or
                              "https://overpass-api.de/api/interpreter",
                              timeout=args.timeout, retries=args.retries)
        else:
            result = sync_epe_ethanol_plants(
                conn, layer_url=args.layer_url or
                "https://gisepeprd2.epe.gov.br/arcgis/rest/services/WMS_Webmap_EPE_Data/MapServer/29",
                page_size=args.page_size, timeout=args.timeout, retries=args.retries)
        print(result)
        return 0
    except Exception as exc:
        parser.exit(1, f"FAIL: {exc}\\n")
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
