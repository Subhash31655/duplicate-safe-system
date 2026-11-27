"""Idempotent additive schema migration for dataset metadata and dataset_records on duplicate_safe_db_test."""

import csv
import hashlib
from pathlib import Path
from sqlalchemy import text
from database import BASE_DIR, engine, SessionLocal, Base
import models


def verify_test_database():
    """Refuse to run against the original duplicate_safe_db database."""
    with engine.connect() as conn:
        db_name = conn.execute(text("SELECT current_database()")).scalar()
    if db_name != "duplicate_safe_db_test":
        raise RuntimeError(
            f"Refusing to alter schema on '{db_name}'. Expected 'duplicate_safe_db_test'."
        )
    return db_name


def apply_upload_schema():
    """Add dataset metadata columns and create dataset_records table."""
    Base.metadata.create_all(bind=engine)

    ddl_statements = [
        "ALTER TABLE datasets ADD COLUMN IF NOT EXISTS sha256_hash VARCHAR(64)",
        "ALTER TABLE datasets ADD COLUMN IF NOT EXISTS column_count INTEGER",
        "ALTER TABLE datasets ADD COLUMN IF NOT EXISTS columns_json JSON",
        "ALTER TABLE datasets ADD COLUMN IF NOT EXISTS delimiter VARCHAR(8)",
        "ALTER TABLE datasets ADD COLUMN IF NOT EXISTS encoding VARCHAR(32)",
        "CREATE INDEX IF NOT EXISTS ix_dataset_records_dataset_id ON dataset_records (dataset_id)",
        "CREATE UNIQUE INDEX IF NOT EXISTS ux_dataset_records_dataset_row ON dataset_records (dataset_id, source_row_id)",
    ]
    with engine.begin() as conn:
        for stmt in ddl_statements:
            conn.execute(text(stmt))


def backfill_legacy_dataset_metadata():
    """Populate sha256_hash, column_count, and columns_json read-only from existing CSVs when missing."""
    upload_dir = BASE_DIR / "uploads"
    db = SessionLocal()
    updated = 0
    try:
        datasets = db.query(models.Dataset).order_by(models.Dataset.id.asc()).all()
        for ds in datasets:
            if not ds.stored_file_name:
                continue
            fpath = upload_dir / ds.stored_file_name
            if not fpath.exists():
                continue

            changed = False
            if not ds.sha256_hash:
                h = hashlib.sha256()
                with fpath.open("rb") as f:
                    for chunk in iter(lambda: f.read(65536), b""):
                        h.update(chunk)
                ds.sha256_hash = h.hexdigest()
                changed = True

            if ds.columns_json is None or ds.column_count is None:
                with fpath.open("r", encoding="utf-8-sig", newline="") as f:
                    reader = csv.reader(f)
                    header = next(reader, None)
                    if header:
                        ds.columns_json = header
                        ds.column_count = len(header)
                        ds.delimiter = ds.delimiter or ","
                        ds.encoding = ds.encoding or "utf-8"
                        changed = True

            if changed:
                updated += 1

        db.commit()
        return updated
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    db_name = verify_test_database()
    apply_upload_schema()
    updated = backfill_legacy_dataset_metadata()
    print(f"Database verified: {db_name}")
    print(f"Upload schema applied cleanly. Metadata backfilled for {updated} existing datasets.")
