"""Hardened streaming CSV upload validation and chunked record ingestion."""

import csv
import hashlib
import os
import tempfile
from pathlib import Path

from fastapi import HTTPException, UploadFile
from sqlalchemy import insert
from sqlalchemy.orm import Session

import models

CHUNK_SIZE = 65536
INGEST_BATCH_SIZE = 2000


def get_upload_limits() -> dict:
    try:
        max_mb = max(1, int(os.getenv("MAX_UPLOAD_MB", "10")))
    except ValueError:
        max_mb = 10

    try:
        max_rows = max(1, int(os.getenv("MAX_UPLOAD_ROWS", "1000")))
    except ValueError:
        max_rows = 1000

    return {
        "max_file_size_mb": max_mb,
        "max_file_size_bytes": max_mb * 1024 * 1024,
        "max_rows": max_rows,
    }


async def stream_upload_to_temp(
    upload_file: UploadFile,
    target_dir: Path,
    max_bytes: int,
    max_mb: int,
) -> tuple[Path, int, str]:
    """Stream UploadFile to a temporary CSV file while computing SHA-256 and enforcing size cap."""
    target_dir.mkdir(parents=True, exist_ok=True)
    temp_fd, temp_name = tempfile.mkstemp(prefix="upload_", suffix=".tmp", dir=str(target_dir))
    temp_path = Path(temp_name)
    hasher = hashlib.sha256()
    total_bytes = 0

    try:
        with os.fdopen(temp_fd, "wb") as out_file:
            while True:
                chunk = await upload_file.read(CHUNK_SIZE)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise HTTPException(
                        status_code=400,
                        detail=f"File size must not exceed {max_mb} MB",
                    )
                hasher.update(chunk)
                out_file.write(chunk)

        if total_bytes == 0:
            raise HTTPException(status_code=400, detail="Uploaded CSV file is empty")

        return temp_path, total_bytes, hasher.hexdigest()
    except Exception:
        if temp_path.exists():
            temp_path.unlink(missing_ok=True)
        raise


def _detect_delimiter(sample_text: str) -> str:
    first_line = sample_text.splitlines()[0] if sample_text.splitlines() else ""
    if "," in first_line:
        return ","
    for candidate in (";", "\t", "|"):
        if candidate in first_line:
            try:
                dialect = csv.Sniffer().sniff(sample_text, delimiters=",;\t|")
                return dialect.delimiter
            except csv.Error:
                return candidate
    return ","


def validate_csv_file(file_path: Path, max_rows: int) -> dict:
    """Validate UTF-8 encoding, headers, duplicate columns, and row column alignment."""
    try:
        with file_path.open("r", encoding="utf-8-sig", newline="") as f:
            sample = f.read(8192)
    except UnicodeDecodeError:
        raise HTTPException(
            status_code=400,
            detail="CSV file must be UTF-8 encoded",
        )

    if not sample.strip():
        raise HTTPException(status_code=400, detail="CSV file is empty")

    delimiter = _detect_delimiter(sample)
    row_count = 0
    malformed_rows = []

    try:
        with file_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f, delimiter=delimiter)
            header = next(reader, None)
            if not header:
                raise HTTPException(status_code=400, detail="CSV header row is missing")

            columns = []
            seen_columns = set()
            for idx, col in enumerate(header, start=1):
                cleaned = col.strip()
                if not cleaned:
                    raise HTTPException(
                        status_code=400,
                        detail=f"CSV header contains an empty column name at position {idx}",
                    )
                if cleaned in seen_columns:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Duplicate column name detected: '{cleaned}'",
                    )
                seen_columns.add(cleaned)
                columns.append(cleaned)

            expected_cols = len(columns)

            for line_number, row in enumerate(reader, start=2):
                # Skip a single completely blank trailing line if present
                if not row:
                    continue
                row_count += 1
                if row_count > max_rows:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Row count exceeds maximum limit of {max_rows:,} records",
                    )
                if len(row) != expected_cols:
                    malformed_rows.append(line_number)
                    if len(malformed_rows) >= 10:
                        break
    except HTTPException:
        raise
    except (UnicodeDecodeError, csv.Error) as exc:
        raise HTTPException(status_code=400, detail=f"Invalid CSV format: {exc}")

    if malformed_rows:
        row_list = ", ".join(str(n) for n in malformed_rows)
        suffix = " (and more)" if len(malformed_rows) >= 10 else ""
        raise HTTPException(
            status_code=400,
            detail=f"Malformed CSV rows with column count mismatch at line(s): {row_list}{suffix}",
        )

    if row_count == 0:
        raise HTTPException(
            status_code=400,
            detail="CSV file contains headers only and no data records",
        )

    return {
        "columns": columns,
        "column_count": len(columns),
        "row_count": row_count,
        "delimiter": delimiter,
        "encoding": "utf-8",
    }


def ingest_csv_records_in_chunks(
    db: Session,
    dataset_id: int,
    file_path: Path,
    columns: list[str],
    delimiter: str = ",",
    batch_size: int = INGEST_BATCH_SIZE,
) -> int:
    """Stream CSV rows as exact strings into dataset_records in chunks."""
    batch = []
    source_row_id = 0

    with file_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, delimiter=delimiter)
        next(reader, None)  # skip header

        for row in reader:
            if not row:
                continue
            raw_record = {col: val for col, val in zip(columns, row)}
            batch.append(
                {
                    "dataset_id": dataset_id,
                    "source_row_id": source_row_id,
                    "raw_data": raw_record,
                    "normalized_data": None,
                    "is_excluded": False,
                    "exclusion_reason": None,
                }
            )
            source_row_id += 1

            if len(batch) >= batch_size:
                db.execute(insert(models.DatasetRecord), batch)
                batch.clear()

    if batch:
        db.execute(insert(models.DatasetRecord), batch)
        batch.clear()

    return source_row_id
