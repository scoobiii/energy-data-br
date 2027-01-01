#!/usr/bin/env python3
"""CLI unificada para energy-data-br."""
import argparse
import sys
import sqlite3
import json
from pathlib import Path

def main():
    parser = argparse.ArgumentParser(description="ETL de dados de energia do Brasil")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # sync
    sync = subparsers.add_parser("sync", help="Sincroniza dados")
    sync.add_argument("--source", choices=["aneel", "ons"], required=True)
    sync.add_argument("--max-records", type=int, help="Limite de registros")
    sync.add_argument("--days", type=int, default=1, help="Dias para ONS")
    sync.add_argument("--db", default="energy-data-br.sqlite")

    # sync-cobertura (lacunas ONS em relação ao InfraEnergia)
    cob = subparsers.add_parser("sync-cobertura", help="Sincroniza balanço/capacidade/EAR/reservatórios/CKAN do ONS")
    cob.add_argument("--dataset", choices=["balanco", "capacidade", "ear", "reservatorios", "ckan", "all"], default="all")
    cob.add_argument("--db", default="energy-data-br.sqlite")

    # stats
    stats = subparsers.add_parser("stats", help="Estatísticas")
    stats.add_argument("--db", default="energy-data-br.sqlite")

    # export-treemap
    treemap = subparsers.add_parser("export-treemap", help="Exporta treemap")
    treemap.add_argument("--out", default="web/treemap.json")
    treemap.add_argument("--db", default="energy-data-br.sqlite")

    # build-vectors
    vectors = subparsers.add_parser("build-vectors", help="Gera docs para RAG")
    vectors.add_argument("--db", default="energy-data-br.sqlite")

    # serve (API)
    serve = subparsers.add_parser("serve", help="Inicia servidor HTTP com a API")
    serve.add_argument("--host", default="0.0.0.0", help="Host para bind")
    serve.add_argument("--port", type=int, default=8000, help="Porta para bind")
    serve.add_argument("--reload", action="store_true", help="Recarregar automaticamente (desenvolvimento)")

    args = parser.parse_args()

    if args.command == "sync-cobertura":
        sync_cobertura_cmd(args.db, args.dataset)
    elif args.command == "sync":
        if args.source == "aneel":
            sync_aneel(args.db, args.max_records)
        elif args.source == "ons":
            sync_ons(args.db, args.days)
    elif args.command == "stats":
        show_stats(args.db)
    elif args.command == "export-treemap":
        export_treemap_cmd(args.db, args.out)
    elif args.command == "build-vectors":
        build_vectors_cmd(args.db)
    elif args.command == "serve":
        serve_api(args.host, args.port, args.reload)

    return 0

def sync_aneel(db_path, max_records):
    """Sincroniza ANEEL: baixa raw e popula fato."""
    from energy_data_br.aneel.api_client import get_all_records
    from energy_data_br.db import connect, init_db
    from energy_data_br.etl.populate_mmgd_fato import populate_mmgd_fato
    conn = connect(db_path)
    init_db(conn)
    
    print(f"🔄 Sincronizando ANEEL (limite: {max_records or 'todos'})...")
    count = 0
    for rec in get_all_records(max_records=max_records):
        hash_ = rec.get('_hash', '')
        conn.execute(
            """INSERT OR IGNORE INTO mmgd_raw
               (source_resource_id, raw_json, hash)
               VALUES (?, ?, ?)""",
            ("aneel_mmgd", json.dumps(rec, ensure_ascii=False), hash_)
        )
        count += 1
        if max_records and count >= max_records:
            break
        if count % 100 == 0:
            print(f"  {count} registros...")
            conn.commit()
    conn.commit()
    raw_total = conn.execute("SELECT COUNT(*) FROM mmgd_raw").fetchone()[0]
    print(f"✅ {count} novos registros ANEEL (raw total: {raw_total:,})")
    
    fato_antes = conn.execute("SELECT COUNT(*) FROM mmgd_fato").fetchone()[0]
    print(f"🔄 Populando mmgd_fato (já existem {fato_antes:,})...")
    result = populate_mmgd_fato(conn)
    fato_depois = conn.execute("SELECT COUNT(*) FROM mmgd_fato").fetchone()[0]
    print(f"✅ mmgd_fato: {fato_depois:,} registros (+{fato_depois - fato_antes:,})")
    
    conn.close()

def sync_ons(db_path, days):
    """Sincroniza ONS usando fetch_recent_window."""
    from energy_data_br.ons.api_carga import fetch_recent_window
    from energy_data_br.db import connect, init_db
    conn = connect(db_path)
    init_db(conn)
    # Garantir tabela ons_carga (caso schema.sql não tenha)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS ons_carga (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tipo TEXT NOT NULL,
            area TEXT NOT NULL,
            data_json TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    print(f"🔄 Sincronizando ONS (últimos {days} dias)...")
    count = 0
    for rec in fetch_recent_window(days=days):
        conn.execute(
            "INSERT INTO ons_carga (tipo, area, data_json) VALUES (?, ?, ?)",
            (rec.get('_fonte', 'verificada'), rec.get('_area', ''), json.dumps(rec))
        )
        count += 1
        if count % 100 == 0:
            print(f"  {count} registros...")
            conn.commit()
    conn.commit()
    conn.close()
    print(f"✅ {count} registros ONS salvos")

def show_stats(db_path):
    """Mostra estatísticas do banco."""
    if not Path(db_path).exists():
        print(f"❌ Banco {db_path} não encontrado.")
        return
    from energy_data_br.db import connect
    conn = connect(db_path)
    try:
        aneel = conn.execute("SELECT COUNT(*) FROM mmgd_raw").fetchone()[0]
    except sqlite3.OperationalError:
        aneel = 0
    try:
        ons = conn.execute("SELECT COUNT(*) FROM ons_carga").fetchone()[0]
    except sqlite3.OperationalError:
        ons = 0
    print(f"📊 Estatísticas:\n  ANEEL (mmgd_raw): {aneel} registros\n  ONS (ons_carga): {ons} registros")
    conn.close()

def sync_cobertura_cmd(db_path, dataset):
    """Baixa os datasets ONS que faltavam (balanço, capacidade, EAR, reservatórios, CKAN)."""
    from energy_data_br.db import connect, init_db
    from energy_data_br.ons import cobertura
    conn = connect(db_path); init_db(conn); cobertura.init_cobertura_schema(conn)
    if dataset == "all":
        res = cobertura.sync_all_cobertura(conn)
        for nome, n in res.items():
            print(f"  {nome}: {n} linhas" if n >= 0 else f"  {nome}: ERRO (ver sync_runs)")
        try:
            n = cobertura.sync_ckan_catalogo(conn)
            print(f"  ckan_catalogo: {n} datasets")
        except Exception as e:
            print(f"  ckan_catalogo: ERRO {e}")
    elif dataset == "ckan":
        print(f"  ckan_catalogo: {cobertura.sync_ckan_catalogo(conn)} datasets")
    else:
        print(f"  {dataset}: {cobertura.sync_dataset(conn, dataset)} linhas")
    conn.close()

def export_treemap_cmd(db_path, out_path):
    """Exporta treemap Brasil > UF > fonte a partir das views."""
    from energy_data_br.db import connect, init_db
    from energy_data_br.export import export_treemap_json
    conn = connect(db_path); init_db(conn)
    tree = export_treemap_json(conn, out_path)
    conn.close()
    print(f"✅ Treemap exportado para {out_path} ({len(tree.get('children', []))} UFs)")

def build_vectors_cmd(db_path):
    """Gera documentos de texto (RAG) a partir de mmgd_fato."""
    from energy_data_br.db import connect, init_db
    conn = connect(db_path); init_db(conn)
    rows = conn.execute(
        "SELECT cod_empreendimento, siguf, dscfontegeracao, potencia_instalada_kw, modalidade "
        "FROM mmgd_fato WHERE cod_empreendimento IS NOT NULL LIMIT 5000"
    ).fetchall()
    docs = 0
    for r in rows:
        content = (f"Empreendimento {r['cod_empreendimento']} UF {r['siguf']} "
                   f"fonte {r['dscfontegeracao']} potencia {r['potencia_instalada_kw']} kW "
                   f"modalidade {r['modalidade']}")
        conn.execute(
            "INSERT INTO mmgd_vector_docs (doc_id, content, metadata) VALUES (?,?,?)",
            (r["cod_empreendimento"], content, json.dumps(dict(r), ensure_ascii=False)),
        )
        docs += 1
    conn.commit(); conn.close()
    print(f"✅ {docs} documentos RAG gerados")

def serve_api(host: str, port: int, reload: bool):
    """Inicia a API HTTP (http.server + threading, sem dependências)."""
    from energy_data_br.server import run_server
    print(f"🚀 Iniciando API em http://{host}:{port}")
    run_server(host, port)

if __name__ == "__main__":
    sys.exit(main())
