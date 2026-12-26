CREATE TABLE IF NOT EXISTS mmgd_raw (
    row_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_resource_id TEXT NOT NULL,
    ingested_at TEXT NOT NULL DEFAULT (datetime('now')),
    raw_json TEXT NOT NULL,
    hash TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_mmgd_raw_hash ON mmgd_raw(hash);

CREATE TABLE IF NOT EXISTS mmgd_fato (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cod_empreendimento TEXT,
    siguf TEXT,
    dscfontegeracao TEXT,
    potencia_instalada_kw REAL,
    hash TEXT,
    faixa_regulatoria TEXT,
    modalidade TEXT
);

CREATE TABLE IF NOT EXISTS mmgd_vector_docs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id TEXT,
    content TEXT,
    metadata TEXT,
    embedding BLOB
);

CREATE TABLE IF NOT EXISTS ons_carga (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tipo TEXT NOT NULL,
    area TEXT NOT NULL,
    data_json TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_ons_carga_tipo_area ON ons_carga(tipo, area);


-- Geospatial infrastructure: raw source, normalized assets and ingestion evidence.
CREATE TABLE IF NOT EXISTS infra_source (
    source_id TEXT PRIMARY KEY,
    source_name TEXT NOT NULL,
    source_class TEXT NOT NULL,
    source_url TEXT NOT NULL,
    license TEXT,
    attribution TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS infra_asset_raw (
    raw_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL,
    source_record_id TEXT NOT NULL,
    retrieved_at TEXT NOT NULL,
    raw_json TEXT NOT NULL,
    raw_sha256 TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS infra_asset (
    asset_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    source_record_id TEXT NOT NULL,
    asset_type TEXT NOT NULL,
    name TEXT,
    operator TEXT,
    status TEXT,
    geometry_json TEXT,
    tags_json TEXT NOT NULL,
    source_class TEXT NOT NULL,
    observed_at TEXT,
    retrieved_at TEXT NOT NULL,
    record_sha256 TEXT NOT NULL,
    verification_status TEXT NOT NULL DEFAULT 'UNVERIFIED',
    UNIQUE(source_id, source_record_id)
);
CREATE INDEX IF NOT EXISTS idx_infra_asset_type ON infra_asset(asset_type);
CREATE INDEX IF NOT EXISTS idx_infra_asset_source ON infra_asset(source_id);

CREATE TABLE IF NOT EXISTS infra_ingestion_run (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    fetched_count INTEGER NOT NULL DEFAULT 0,
    stored_count INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    query_sha256 TEXT NOT NULL
);
