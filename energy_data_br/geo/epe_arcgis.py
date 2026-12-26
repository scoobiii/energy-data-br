"""EPE ArcGIS ingestion for the official ethanol-plant point layer.

The layer contains producer locations and declared/authorized capacity fields.
It does not provide the geometry of the LOGUM ethanol pipeline network.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

DEFAULT_LAYER_URL = "https://gisepeprd2.epe.gov.br/arcgis/rest/services/WMS_Webmap_EPE_Data/MapServer/29"
SOURCE_ID = "epe_ethanol_plants"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fetch_page(layer_url: str, offset: int, page_size: int = 1000, timeout: int = 60,
               retries: int = 3) -> dict[str, Any]:
    params = urllib.parse.urlencode({
        "where": "1=1", "outFields": "*", "returnGeometry": "true",
        "outSR": "4326", "f": "json", "orderByFields": "OBJECTID ASC",
        "resultOffset": str(offset), "resultRecordCount": str(page_size),
    })
    url = layer_url.rstrip("/") + "/query?" + params
    last_error: Exception | None = None
    for attempt in range(retries):
        req = urllib.request.Request(url, headers={"User-Agent": "energy-data-br/0.3"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            if "error" in payload or not isinstance(payload.get("features"), list):
                raise ValueError(f"ArcGIS query inválida: {payload.get('error', 'features ausente')}")
            return payload
        except Exception as exc:
            last_error = exc
            if attempt + 1 < retries:
                time.sleep(min(2 ** attempt, 8))
    raise RuntimeError(f"falha ArcGIS após {retries} tentativas: {last_error}") from last_error


def ingest_features(conn: sqlite3.Connection, features: list[dict[str, Any]]) -> int:
    from energy_data_br.geo.osm_overpass import init_geo_schema
    init_geo_schema(conn)
    conn.execute(
        "INSERT OR IGNORE INTO infra_source(source_id,source_name,source_class,source_url,license,attribution,created_at) VALUES(?,?,?,?,?,?,?)",
        (SOURCE_ID, "EPE WEBMAP - Plantas de etanol", "official", DEFAULT_LAYER_URL,
         "Conferir metadados do serviço EPE", "Fonte: EPE", _now()),
    )
    retrieved_at = _now()
    count = 0
    for feature in features:
        attrs = feature.get("attributes") or {}
        oid = attrs.get("OBJECTID")
        if oid is None:
            raise ValueError("feature EPE sem OBJECTID; registro não pode ser identificado")
        source_record_id = str(oid)
        geom_raw = feature.get("geometry") or {}
        geom = None
        if geom_raw.get("x") is not None and geom_raw.get("y") is not None:
            geom = {"type": "Point", "coordinates": [geom_raw["x"], geom_raw["y"]]}
        elif attrs.get("Longitude") is not None and attrs.get("Latitude") is not None:
            geom = {"type": "Point", "coordinates": [attrs["Longitude"], attrs["Latitude"]]}
        raw = json.dumps(feature, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        raw_sha = _hash(raw)
        normalized = {
            "source_record_id": source_record_id,
            "asset_type": "ethanol_producer",
            "name": attrs.get("Nome"),
            "status": attrs.get("Situacao"),
            "geometry": geom,
            "attributes": attrs,
        }
        record_sha = _hash(json.dumps(normalized, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        conn.execute("INSERT OR IGNORE INTO infra_asset_raw(source_id,source_record_id,retrieved_at,raw_json,raw_sha256) VALUES(?,?,?,?,?)",
                     (SOURCE_ID, source_record_id, retrieved_at, raw.decode("utf-8"), raw_sha))
        conn.execute("""INSERT INTO infra_asset(
          asset_id,source_id,source_record_id,asset_type,name,operator,status,geometry_json,tags_json,
          source_class,observed_at,retrieved_at,record_sha256,verification_status
        ) VALUES(?,?,?,?,?,?,?,?,?,'official',NULL,?,?, 'UNVERIFIED')
        ON CONFLICT(source_id,source_record_id) DO UPDATE SET
          asset_type=excluded.asset_type,name=excluded.name,status=excluded.status,
          geometry_json=excluded.geometry_json,tags_json=excluded.tags_json,
          retrieved_at=excluded.retrieved_at,record_sha256=excluded.record_sha256,
          verification_status='UNVERIFIED'""",
          (f"epe:{source_record_id}", SOURCE_ID, source_record_id, "ethanol_producer",
           attrs.get("Nome"), None, attrs.get("Situacao"),
           json.dumps(geom, ensure_ascii=False) if geom else None,
           json.dumps(attrs, ensure_ascii=False, sort_keys=True), retrieved_at, record_sha))
        count += 1
    conn.commit()
    return count


def sync_epe_ethanol_plants(conn: sqlite3.Connection, layer_url: str = DEFAULT_LAYER_URL,
                            page_size: int = 1000, timeout: int = 60, retries: int = 3) -> dict[str, Any]:
    if page_size < 1 or page_size > 2000:
        raise ValueError("page_size deve estar entre 1 e 2000")
    from energy_data_br.geo.osm_overpass import init_geo_schema
    init_geo_schema(conn)
    started = _now()
    query_hash = _hash(f"{layer_url}|where=1=1|outFields=*|outSR=4326|orderBy=OBJECTID".encode())
    cur = conn.execute("INSERT INTO infra_ingestion_run(source_id,started_at,status,query_sha256) VALUES(?,?,?,?)",
                       (SOURCE_ID, started, "RUNNING", query_hash))
    run_id = cur.lastrowid
    conn.commit()
    fetched = stored = offset = 0
    try:
        while True:
            payload = fetch_page(layer_url, offset, page_size, timeout, retries)
            features = payload["features"]
            if not features:
                break
            fetched += len(features)
            stored += ingest_features(conn, features)
            offset += len(features)
            if len(features) < page_size or not payload.get("exceededTransferLimit", False):
                break
        conn.execute("UPDATE infra_ingestion_run SET finished_at=?,status='PASS',fetched_count=?,stored_count=? WHERE run_id=?",
                     (_now(), fetched, stored, run_id))
        conn.commit()
        return {"run_id": run_id, "status": "PASS", "fetched_count": fetched,
                "stored_count": stored, "verification_status": "UNVERIFIED",
                "source_class": "official", "query_sha256": query_hash}
    except Exception as exc:
        conn.execute("UPDATE infra_ingestion_run SET finished_at=?,status='FAIL',fetched_count=?,stored_count=?,error=? WHERE run_id=?",
                     (_now(), fetched, stored, str(exc)[:2000], run_id))
        conn.commit()
        raise
