"""Cloud deployment adapters (PostgreSQL & S3-compatible object storage) for Sentinel AI.

Local desktop & LAN deployments continue to use SQLite (society.db) and local
disk storage by default. Setting SENTINEL_DB_BACKEND=postgres or
SENTINEL_STORAGE_BACKEND=s3 activates cloud adapters and migration utilities.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import sqlite3
from typing import Any, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class CloudConfig:
    db_backend: str
    database_url: str
    storage_backend: str
    s3_bucket: str
    s3_region: str
    s3_endpoint_url: Optional[str]


def get_cloud_config() -> CloudConfig:
    return CloudConfig(
        db_backend=os.environ.get("SENTINEL_DB_BACKEND", "sqlite").strip().lower() or "sqlite",
        database_url=os.environ.get("SENTINEL_DATABASE_URL", "").strip(),
        storage_backend=os.environ.get("SENTINEL_STORAGE_BACKEND", "local").strip().lower() or "local",
        s3_bucket=os.environ.get("SENTINEL_S3_BUCKET", "").strip(),
        s3_region=os.environ.get("SENTINEL_S3_REGION", "ap-south-1").strip() or "ap-south-1",
        s3_endpoint_url=os.environ.get("SENTINEL_S3_ENDPOINT_URL", "").strip() or None,
    )


def _pg_column_type(sqlite_type: str, is_pk: bool) -> str:
    t = str(sqlite_type or "TEXT").strip().upper()
    if is_pk and "INT" in t:
        return "BIGSERIAL PRIMARY KEY"
    if "INT" in t:
        return "BIGINT"
    if any(k in t for k in ("REAL", "FLOA", "DOUB")):
        return "DOUBLE PRECISION"
    if "BLOB" in t:
        return "BYTEA"
    return "TEXT"


def translate_sqlite_ddl_to_postgres(table_name: str, conn: sqlite3.Connection) -> str:
    """Generate PostgreSQL CREATE TABLE DDL from an existing SQLite table."""
    cols = conn.execute(f'PRAGMA table_info("{table_name}")').fetchall()
    if not cols:
        raise ValueError(f"Table '{table_name}' has no columns.")

    pk_count = sum(1 for c in cols if c[5] > 0)
    col_defs: List[str] = []
    pk_cols: List[str] = []

    for cid, name, ctype, notnull, dflt, pk in cols:
        is_single_pk = pk > 0 and pk_count == 1
        pg_type = _pg_column_type(ctype, is_single_pk)
        parts = [f'"{name}"', pg_type]
        if notnull and not is_single_pk:
            parts.append("NOT NULL")
        col_defs.append(" ".join(parts))
        if pk > 0 and pk_count > 1:
            pk_cols.append(f'"{name}"')

    if pk_cols:
        col_defs.append(f"PRIMARY KEY ({', '.join(pk_cols)})")

    return f'CREATE TABLE IF NOT EXISTS "{table_name}" (\n  ' + ",\n  ".join(col_defs) + "\n);"


def migrate_sqlite_to_postgres(
    sqlite_path: str | Path = PROJECT_ROOT / "society.db",
    pg_dsn: Optional[str] = None,
    dry_run: bool = True,
) -> Dict[str, Any]:
    """Inspect or migrate all user tables from society.db to PostgreSQL."""
    sqlite_path = Path(sqlite_path)
    if not sqlite_path.is_file():
        raise FileNotFoundError(f"SQLite database not found: {sqlite_path}")

    cfg = get_cloud_config()
    dsn = pg_dsn or cfg.database_url

    sconn = sqlite3.connect(str(sqlite_path))
    try:
        tables = [
            r[0]
            for r in sconn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name != 'sqlite_sequence' ORDER BY name"
            ).fetchall()
        ]
        summary: Dict[str, int] = {}
        ddl_statements: List[str] = []

        for tbl in tables:
            count = sconn.execute(f'SELECT COUNT(*) FROM "{tbl}"').fetchone()[0]
            summary[tbl] = int(count)
            ddl_statements.append(translate_sqlite_ddl_to_postgres(tbl, sconn))

        if dry_run:
            return {
                "mode": "dry_run",
                "tables": len(tables),
                "total_rows": sum(summary.values()),
                "row_counts": summary,
                "ddl_preview": ddl_statements[:3],
            }

        if not dsn:
            raise ValueError("SENTINEL_DATABASE_URL or pg_dsn is required when dry_run=False.")

        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError("Install psycopg[binary] (requirements-cloud.txt) for live PostgreSQL migration.") from exc

        with psycopg.connect(dsn) as pconn:
            with pconn.cursor() as cur:
                for ddl in ddl_statements:
                    cur.execute(ddl)
                for tbl in tables:
                    rows = sconn.execute(f'SELECT * FROM "{tbl}"').fetchall()
                    if not rows:
                        continue
                    cols = [r[1] for r in sconn.execute(f'PRAGMA table_info("{tbl}")').fetchall()]
                    col_list = ", ".join(f'"{c}"' for c in cols)
                    placeholders = ", ".join("%s" for _ in cols)
                    cur.executemany(
                        f'INSERT INTO "{tbl}" ({col_list}) VALUES ({placeholders}) ON CONFLICT DO NOTHING',
                        rows,
                    )
            pconn.commit()

        return {
            "mode": "migrated",
            "tables": len(tables),
            "total_rows": sum(summary.values()),
            "row_counts": summary,
        }
    finally:
        sconn.close()


def upload_media_asset(local_path: str | Path, object_key: str) -> str:
    """Upload a QR pass or attachment to S3/MinIO when configured, else keep local."""
    local_path = Path(local_path)
    if not local_path.is_file():
        raise FileNotFoundError(f"Asset not found: {local_path}")

    cfg = get_cloud_config()
    if cfg.storage_backend != "s3":
        return str(local_path)

    if not cfg.s3_bucket:
        raise ValueError("SENTINEL_S3_BUCKET must be set when SENTINEL_STORAGE_BACKEND=s3.")

    try:
        import boto3
    except ImportError as exc:
        raise RuntimeError("Install boto3 (requirements-cloud.txt) for S3 object storage.") from exc

    client = boto3.client(
        "s3",
        region_name=cfg.s3_region,
        endpoint_url=cfg.s3_endpoint_url,
    )
    client.upload_file(str(local_path), cfg.s3_bucket, object_key)
    return f"s3://{cfg.s3_bucket}/{object_key}"
