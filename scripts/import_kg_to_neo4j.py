#!/usr/bin/env python3
"""Import a materialized ClaimAssertion KG snapshot into Neo4j."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.kg.neo4j_import import import_bundle_to_neo4j, load_env, load_materialized_bundle


def main() -> None:
    env = load_env(PROJECT_ROOT / ".env")

    parser = argparse.ArgumentParser(
        description="Import outputs/KG into Neo4j through the transactional HTTP endpoint.",
    )
    parser.add_argument("--kg-dir", default=env.get("KG_INPUT_DIR", "outputs/KG/KDIGO2025"), help="KDIGO2025 materialized KG directory.")
    parser.add_argument("--http-url", default=env.get("NEO4J_HTTP_URL", "http://localhost:7475"))
    parser.add_argument("--database", default=env.get("NEO4J_DATABASE", "neo4j"))
    parser.add_argument("--user", default=env.get("NEO4J_USER", "neo4j"))
    parser.add_argument("--password", default=env.get("NEO4J_PASSWORD"))
    parser.add_argument("--batch-size", type=int, default=500)
    parser.add_argument("--clear", action="store_true", help="Delete existing KG nodes with the managed business labels before import.")
    parser.add_argument("--dry-run", action="store_true", help="Build batches and print counts without writing to Neo4j.")
    args = parser.parse_args()

    if not args.password:
        raise SystemExit("Missing Neo4j password. Set NEO4J_PASSWORD in .env or pass --password.")

    kg_dir = Path(args.kg_dir)
    bundle = load_materialized_bundle(kg_dir)
    batches = import_bundle_to_neo4j(
        bundle=bundle,
        http_url=args.http_url,
        database=args.database,
        user=args.user,
        password=args.password,
        batch_size=args.batch_size,
        clear=args.clear,
        dry_run=args.dry_run,
    )

    total_rows = sum(batch.row_count for batch in batches)
    action = "Prepared" if args.dry_run else "Imported"
    print(f"{action} {len(batches)} Neo4j batches / {total_rows} rows")
    for batch in batches:
        print(f"{batch.label}: {batch.row_count}")


if __name__ == "__main__":
    main()
