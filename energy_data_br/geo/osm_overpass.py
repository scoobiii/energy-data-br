"""Idempotent OSM/Overpass collector for mapped electricity infrastructure.

OSM is collaborative discovery data, not an official asset registry.
All ingested records start as UNVERIFIED and retain source payload + hashes.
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

DEFAULT_ENDPOINT = "https://overpass-api.de/api/interpreter"
POWER_TAGS = {"line", "minor_line", "substation", "transformer", "plant", "generator", "cable", "busbar"}


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def build_query(bbox: tuple[float, float, float, float]) -> str:
    south, west, north, east = bbox
    if not (-90 <= south < north <= 90 and -180 <= west < east <= 180):
        raise ValueError("bbox inválido; esperado south,west,north,east")
    box = f"{south},{west},{north},{east}"
    return (
        "[out:json][timeout:90];("
        f'way["power"~"^(line|minor_line|cable|busbar)$"]({box});'
        f'node["power"~"^(substation|transformer|plant|generator)$"]({box});'
        f'way["power"~"^(substation|plant)$"]({box});'
        f'relation["power"~"^(line|substation|plant)$"]({box});'
        ");out body geom;"
    )


def _geometry(element: dict[str, Any]) -> dict[str, Any] | None:
    if element.get("type") == "node" and "lat" in element and "lon" in element:
        return {"type": "Point", "coordinates": [element["lon"], element["lat"]]}
    points = element.get("geometry")
    if isinstance(points, list) and len(points) >= 2:
        coords = [[p["lon"], p["lat"]] for p in points if "lon" in p and "lat" in p]
        if len(coords) >= 2:
            if coords[0] == coords[-1] and len(coords) >= 4:
                return {"type": "Polygon", "coordinates": [coords]}
            return {"type": "LineString", "coordinates": coords}
    center = element.get("center")
    if center and "lat" in center and "lon" in center:
        return {"type": "Point", "coordinates": [center["lon"], center["lat"]]}
    return None


def _asset_type(tags: dict[str, str]) -> str:
    power = tags.get("power", "unknown")
    return {
        "line": "power_line", "minor_line": "power_line", "cable": "power_line",
        "busbar": "power_line", "substation": "substation", "transformer": "transformer",
        "plant": "generation_plant", "generator": "generation_unit",
    }.get(power, "power_infrastructure_unknown")


def init_geo_schema(conn: sqlite3.Connection) -> None:
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS infra_source (
      source_id TEXT PRIMARY KEY, source_name TEXT NOT NULL, source_class TEXT NOT NULL,
      source_url TEXT NOT NULL, license TEXT, attribution TEXT, created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS infra_asset_raw (
      raw_id INTEGER PRIMARY KEY AUTOINCREMENT, source_id TEXT NOT NULL,
      source_record_id TEXT NOT NULL, retrieved_at TEXT NOT NULL,
      raw_json TEXT NOT NULL, raw_sha256 TEXT NOT NULL UNIQUE
    );
    CREATE TABLE IF NOT EXISTS infra_asset (
      asset_id TEXT PRIMARY KEY, source_id TEXT NOT NULL, source_record_id TEXT NOT NULL,
      asset_type TEXT NOT NULL, name TEXT, operator TEXT, status TEXT,
      geometry_json TEXT, tags_json TEXT NOT NULL, source_class TEXT NOT NULL,
      observed_at TEXT, retrieved_at TEXT NOT NULL, record_sha256 TEXT NOT NULL,
      verification_status TEXT NOT NULL DEFAULT 'UNVERIFIED',
      UNIQUE(source_id, source_record_id)
    );
    CREATE TABLE IF NOT EXISTS infra_ingestion_run (
      run_id INTEGER PRIMARY KEY AUTOINCREMENT, source_id TEXT NOT NULL,
      started_at TEXT NOT NULL, finished_at TEXT, status TEXT NOT NULL,
      fetched_count INTEGER NOT NULL DEFAULT 0, stored_count INTEGER NOT NULL DEFAULT 0,
      error TEXT, query_sha256 TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_infra_asset_type ON infra_asset(asset_type);
    CREATE INDEX IF NOT EXISTS idx_infra_asset_source ON infra_asset(source_id);
    """)
    conn.execute(
        "INSERT OR IGNORE INTO infra_source(source_id,source_name,source_class,source_url,license,attribution,created_at) VALUES(?,?,?,?,?,?,?)",
        ("osm_overpass", "OpenStreetMap via Overpass API", "collaborative", DEFAULT_ENDPOINT,
         "ODbL-1.0", "© OpenStreetMap contributors", _utcnow()),
    )
    conn.commit()


def fetch_overpass(query: str, endpoint: str = DEFAULT_ENDPOINT, timeout: int = 120,
                   retries: int = 3, user_agent: str = "energy-data-br/0.3 (+https://github.com/scoobiii/energy-data-br)") -> dict[str, Any]:
    body = urllib.parse.urlencode({"data": query}).encode("utf-8")
    last_error: Exception | None = None
    for attempt in range(retries):
        request = urllib.request.Request(endpoint, data=body, headers={
            "Content-Type": "application/x-www-form-urlencoded", "User-Agent": user_agent,
        })
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list):
                raise ValueError("resposta Overpass sem elements[]")
            return payload
        except Exception as exc:  # network and transient service errors
            last_error = exc
            if attempt + 1 < retries:
                time.sleep(min(2 ** attempt, 8))
    raise RuntimeError(f"falha Overpass após {retries} tentativas: {last_error}") from last_error


def ingest_elements(conn: sqlite3.Connection, elements: list[dict[str, Any]]) -> tuple[int, int]:
    init_geo_schema(conn)
    retrieved_at = _utcnow()
    stored = 0
    for element in elements:
        tags = element.get("tags") or {}
        power = tags.get("power")
        if power not in POWER_TAGS:
            continue
        source_record_id = f"{element.get('type')}:{element.get('id')}"
        raw_bytes = json.dumps(element, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        raw_hash = _sha256(raw_bytes)
        geom = _geometry(element)
        record = {
            "source_record_id": source_record_id, "asset_type": _asset_type(tags),
            "name": tags.get("name"), "operator": tags.get("operator"),
            "status": tags.get("operational:status") or tags.get("status"),
            "geometry": geom, "tags": tags,
        }
        record_hash = _sha256(json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        conn.execute(
            "INSERT OR IGNORE INTO infra_asset_raw(source_id,source_record_id,retrieved_at,raw_json,raw_sha256) VALUES(?,?,?,?,?)",
            ("osm_overpass", source_record_id, retrieved_at, raw_bytes.decode("utf-8"), raw_hash),
        )
        conn.execute("""INSERT INTO infra_asset(
          asset_id,source_id,source_record_id,asset_type,name,operator,status,geometry_json,tags_json,
          source_class,observed_at,retrieved_at,record_sha256,verification_status
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,'UNVERIFIED')
        ON CONFLICT(source_id,source_record_id) DO UPDATE SET
          asset_type=excluded.asset_type,name=excluded.name,operator=excluded.operator,status=excluded.status,
          geometry_json=excluded.geometry_json,tags_json=excluded.tags_json,
          retrieved_at=excluded.retrieved_at,record_sha256=excluded.record_sha256,
          verification_status='UNVERIFIED'""",
          (f"osm:{source_record_id}", "osm_overpass", source_record_id, record["asset_type"],
           record["name"], record["operator"], record["status"],
           json.dumps(geom, ensure_ascii=False) if geom else None,
           json.dumps(tags, ensure_ascii=False, sort_keys=True), "collaborative",
           element.get("timestamp"), retrieved_at, record_hash),
        )
        stored += 1
    conn.commit()
    return len(elements), stored


def sync_osm(conn: sqlite3.Connection, bbox: tuple[float, float, float, float],
             endpoint: str = DEFAULT_ENDPOINT, timeout: int = 120, retries: int = 3) -> dict[str, Any]:
    init_geo_schema(conn)
    query = build_query(bbox)
    started = _utcnow()
    query_hash = _sha256(query.encode("utf-8"))
    cur = conn.execute(
        "INSERT INTO infra_ingestion_run(source_id,started_at,status,query_sha256) VALUES(?,?,?,?)",
        ("osm_overpass", started, "RUNNING", query_hash),
    )
    run_id = cur.lastrowid
    conn.commit()
    try:
        payload = fetch_overpass(query, endpoint=endpoint, timeout=timeout, retries=retries)
        fetched, stored = ingest_elements(conn, payload["elements"])
        conn.execute("UPDATE infra_ingestion_run SET finished_at=?,status='PASS',fetched_count=?,stored_count=? WHERE run_id=?",
                     (_utcnow(), fetched, stored, run_id))
        conn.commit()
        return {"run_id": run_id, "status": "PASS", "fetched_count": fetched,
                "stored_count": stored, "verification_status": "UNVERIFIED",
                "source_class": "collaborative", "query_sha256": query_hash}
    except Exception as exc:
        conn.execute("UPDATE infra_ingestion_run SET finished_at=?,status='FAIL',error=? WHERE run_id=?",
                     (_utcnow(), str(exc)[:2000], run_id))
        conn.commit()
        raise
