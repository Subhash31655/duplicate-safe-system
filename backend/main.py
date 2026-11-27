import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import pandas as pd
from decimal import Decimal, InvalidOperation
from data_quality import generate_quality_report
from data_quality import analyze_dataset_structure
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from cleaned_dataset import generate_cleaned_dataset
from safe_merge import safe_merge_records
from automated_repair import suggest_repair
import json
from merge_diagnostics import diagnose_duplicate_group
import csv
from fastapi import UploadFile, File, HTTPException, Body, Request, Response, Query
from fastapi import FastAPI, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import func, or_
from duplicate_detection import detect_duplicates as run_duplicate_detection
from database import get_db
from fastapi.responses import StreamingResponse
from quality_pdf import generate_quality_pdf
import auth
import ingestion
import models
import threading
from datetime import datetime, timezone

# Prevent simultaneous duplicate detection requests
detection_locks = {}
detection_locks_guard = threading.Lock()
app = FastAPI(
    title="Duplicate-Safe Data Merge API",
    description="Backend API for duplicate detection and safe data merging",
    version="1.0.0"
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Home endpoint
@app.get("/")
def home():
    return {
        "message": "Duplicate-Safe Data Merge API is running",
        "status": "success"
    }


# Health check endpoint
@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }


class RegisterRequest(BaseModel):
    full_name: str
    email: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str
    remember_me: bool = False


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


@app.post("/auth/register", status_code=201)
def register_user(
    payload: RegisterRequest,
    response: Response,
    db: Session = Depends(get_db),
):
    full_name = payload.full_name.strip()
    if not full_name or len(full_name) > 150:
        raise HTTPException(
            status_code=400,
            detail="Full name is required and must be 150 characters or fewer",
        )

    email_clean = auth.validate_email(payload.email)
    email_norm = auth.normalize_email(email_clean)

    if len(payload.password) < 6 or len(payload.password) > 128:
        raise HTTPException(
            status_code=400,
            detail="Password must be between 6 and 128 characters",
        )

    existing = (
        db.query(models.User)
        .filter(models.User.email_normalized == email_norm)
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists",
        )

    user = models.User(
        full_name=full_name,
        email=email_clean,
        email_normalized=email_norm,
        password_hash=auth.hash_password(payload.password),
        role="user",
        is_active=True,
        must_change_password=False,
    )
    db.add(user)
    db.flush()

    raw_token, session_obj = auth.create_session(db, user, remember_me=False)
    db.commit()
    db.refresh(user)

    auth.set_session_cookie(response, raw_token, remember_me=False)

    return {
        "message": "Account created successfully",
        "user": auth.serialize_user(user, csrf_token=session_obj.csrf_token),
    }


@app.post("/auth/login")
def login_user(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    client_ip = auth.get_client_ip(request)
    email_norm = auth.normalize_email(payload.email)

    auth.login_rate_limiter.check_allowed(client_ip, email_norm)

    user = (
        db.query(models.User)
        .filter(models.User.email_normalized == email_norm)
        .first()
    )

    if (
        not user
        or not user.is_active
        or not auth.verify_password(payload.password, user.password_hash)
    ):
        auth.login_rate_limiter.record_failure(client_ip, email_norm)
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password",
        )

    auth.login_rate_limiter.reset(client_ip, email_norm)
    raw_token, session_obj = auth.create_session(
        db, user, remember_me=payload.remember_me
    )
    db.commit()

    auth.set_session_cookie(response, raw_token, remember_me=payload.remember_me)

    return {
        "message": "Signed in successfully",
        "user": auth.serialize_user(user, csrf_token=session_obj.csrf_token),
    }


@app.post("/auth/logout")
def logout_user(
    request: Request,
    response: Response,
    session_and_user: tuple[models.UserSession, models.User] = Depends(auth.get_session_and_user),
    _: models.User = Depends(auth.verify_csrf),
    db: Session = Depends(get_db),
):
    session_obj, _user = session_and_user
    session_obj.revoked_at = datetime.now(timezone.utc)
    db.commit()
    auth.clear_session_cookie(response)
    return {"message": "Signed out successfully"}


@app.get("/auth/me")
def get_me(
    session_and_user: tuple[models.UserSession, models.User] = Depends(auth.get_session_and_user),
):
    session_obj, user = session_and_user
    return {
        "user": auth.serialize_user(user, csrf_token=session_obj.csrf_token),
    }


@app.post("/auth/change-password")
def change_password(
    payload: ChangePasswordRequest,
    session_and_user: tuple[models.UserSession, models.User] = Depends(auth.get_session_and_user),
    _: models.User = Depends(auth.verify_csrf),
    db: Session = Depends(get_db),
):
    session_obj, user = session_and_user

    if not auth.verify_password(payload.current_password, user.password_hash):
        raise HTTPException(
            status_code=400,
            detail="Current password is incorrect",
        )

    if len(payload.new_password) < 6 or len(payload.new_password) > 128:
        raise HTTPException(
            status_code=400,
            detail="New password must be between 6 and 128 characters",
        )

    if payload.new_password == payload.current_password:
        raise HTTPException(
            status_code=400,
            detail="New password must be different from your current password",
        )

    user.password_hash = auth.hash_password(payload.new_password)
    user.must_change_password = False

    now = datetime.now(timezone.utc)
    (
        db.query(models.UserSession)
        .filter(
            models.UserSession.user_id == user.id,
            models.UserSession.id != session_obj.id,
            models.UserSession.revoked_at.is_(None),
        )
        .update({models.UserSession.revoked_at: now}, synchronize_session=False)
    )

    db.commit()
    db.refresh(user)

    return {
        "message": "Password updated successfully",
        "user": auth.serialize_user(user, csrf_token=session_obj.csrf_token),
    }


DATASET_SORT_COLUMNS = {
    "id": models.Dataset.id,
    "created_at": models.Dataset.created_at,
    "dataset_name": models.Dataset.dataset_name,
    "file_name": models.Dataset.file_name,
    "row_count": models.Dataset.row_count,
    "status": models.Dataset.status,
}


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _get_dataset_duplicate_count(db: Session, dataset_id: int) -> int:
    latest_job = (
        db.query(models.ProcessingJob)
        .filter(
            models.ProcessingJob.dataset_id == dataset_id,
            models.ProcessingJob.job_type == "duplicate_detection",
            models.ProcessingJob.status == "completed",
        )
        .order_by(models.ProcessingJob.id.desc())
        .first()
    )
    if not latest_job:
        return 0
    groups = (
        db.query(models.DuplicateGroup)
        .filter(
            models.DuplicateGroup.dataset_id == dataset_id,
            models.DuplicateGroup.job_id == latest_job.id,
        )
        .all()
    )
    return sum(max(group.duplicate_count - 1, 0) for group in groups)


def _has_stored_csv_file(dataset: models.Dataset) -> bool:
    return bool(
        dataset.stored_file_name
        and (Path(UPLOAD_DIR) / dataset.stored_file_name).is_file()
    )


def _serialize_dataset_summary(
    dataset: models.Dataset,
    duplicate_count: int | None = None,
    stored_record_count: int | None = None,
) -> dict:
    payload = {
        "id": dataset.id,
        "dataset_name": dataset.dataset_name,
        "file_name": dataset.file_name,
        "file_size": dataset.file_size,
        "row_count": dataset.row_count,
        "column_count": dataset.column_count,
        "columns": dataset.columns_json or [],
        "sha256_hash": dataset.sha256_hash,
        "delimiter": dataset.delimiter,
        "encoding": dataset.encoding,
        "status": dataset.status,
        "created_at": dataset.created_at,
        "has_stored_file": _has_stored_csv_file(dataset),
    }
    if duplicate_count is not None:
        payload["duplicate_count"] = duplicate_count
    if stored_record_count is not None:
        payload["stored_record_count"] = stored_record_count
    return payload


def _preview_from_csv_fallback(
    dataset: models.Dataset,
    file_path: Path,
    page: int,
    page_size: int,
    search: str,
) -> dict:
    delimiter = dataset.delimiter or ","
    encoding = "utf-8-sig"
    search_term = search.strip().lower()
    offset = (page - 1) * page_size
    end_idx = offset + page_size

    columns = list(dataset.columns_json or [])
    matched_records = []
    total_matches = 0

    try:
        with file_path.open("r", encoding=encoding, newline="") as f:
            reader = csv.reader(f, delimiter=delimiter)
            header = next(reader, None)
            if header:
                columns = [col.strip() for col in header]

            source_row_id = 0
            for row in reader:
                if not row:
                    continue
                if search_term:
                    if any(search_term in str(cell).lower() for cell in row):
                        if offset <= total_matches < end_idx:
                            matched_records.append(
                                {
                                    "source_row_id": source_row_id,
                                    "values": {
                                        col: row[idx] if idx < len(row) else ""
                                        for idx, col in enumerate(columns)
                                    },
                                }
                            )
                        total_matches += 1
                else:
                    if offset <= total_matches < end_idx:
                        matched_records.append(
                            {
                                "source_row_id": source_row_id,
                                "values": {
                                    col: row[idx] if idx < len(row) else ""
                                    for idx, col in enumerate(columns)
                                },
                            }
                        )
                    total_matches += 1
                source_row_id += 1
    except (OSError, UnicodeDecodeError, csv.Error):
        return {
            "dataset_id": dataset.id,
            "source": "unavailable",
            "preview_available": False,
            "message": "Could not read stored CSV file for preview.",
            "columns": columns,
            "total": 0,
            "page": page,
            "page_size": page_size,
            "total_pages": 1,
            "records": [],
        }

    total_pages = max(1, (total_matches + page_size - 1) // page_size)
    return {
        "dataset_id": dataset.id,
        "source": "csv_fallback",
        "preview_available": True,
        "message": None,
        "columns": columns,
        "total": total_matches,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "records": matched_records,
    }


# Get all datasets (backward-compatible array or paginated response)
@app.get("/datasets")
def get_datasets(
    paginated: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    search: str = "",
    status: str = "",
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    current_user: models.User = Depends(auth.require_active_workspace_user),
    db: Session = Depends(get_db),
):
    query = db.query(models.Dataset).filter(models.Dataset.user_id == current_user.id)

    if not paginated:
        return query.all()

    sort_column = DATASET_SORT_COLUMNS.get(sort_by)
    if sort_column is None:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid sort_by field. Allowed: {', '.join(DATASET_SORT_COLUMNS.keys())}",
        )

    sort_dir_clean = sort_dir.strip().lower()
    if sort_dir_clean not in ("asc", "desc"):
        raise HTTPException(
            status_code=400,
            detail="Invalid sort_dir. Must be 'asc' or 'desc'",
        )

    search_clean = search.strip()
    if search_clean:
        pattern = f"%{_escape_like(search_clean)}%"
        query = query.filter(
            or_(
                models.Dataset.dataset_name.ilike(pattern, escape="\\"),
                models.Dataset.file_name.ilike(pattern, escape="\\"),
            )
        )

    status_clean = status.strip().lower()
    if status_clean and status_clean != "all":
        query = query.filter(func.lower(models.Dataset.status) == status_clean)

    total = query.count()
    order_expr = sort_column.asc() if sort_dir_clean == "asc" else sort_column.desc()
    rows = (
        query.order_by(order_expr, models.Dataset.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    total_pages = max(1, (total + page_size - 1) // page_size)
    return {
        "items": [_serialize_dataset_summary(ds) for ds in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


# Get duplicate counts for all datasets
@app.get("/datasets/duplicate-counts")
def get_dataset_duplicate_counts(
    current_user: models.User = Depends(auth.require_active_workspace_user),
    db: Session = Depends(get_db)
):
    datasets = (
        db.query(models.Dataset)
        .filter(models.Dataset.user_id == current_user.id)
        .all()
    )

    return [
        {
            "dataset_id": dataset.id,
            "duplicate_count": _get_dataset_duplicate_count(db, dataset.id),
        }
        for dataset in datasets
    ]


# Dashboard statistics
@app.get("/dashboard/stats")
def get_dashboard_stats(
    current_user: models.User = Depends(auth.require_active_workspace_user),
    db: Session = Depends(get_db),
):

    # Total uploaded datasets
    total_datasets = (
        db.query(models.Dataset)
        .filter(models.Dataset.user_id == current_user.id)
        .count()
    )

    # Latest duplicate detection job for each owned dataset
    latest_jobs = (
        db.query(
            models.ProcessingJob.dataset_id,
            func.max(models.ProcessingJob.id).label("latest_job_id")
        )
        .join(models.Dataset, models.ProcessingJob.dataset_id == models.Dataset.id)
        .filter(
            models.Dataset.user_id == current_user.id,
            models.ProcessingJob.job_type == "duplicate_detection",
            models.ProcessingJob.status == "completed"
        )
        .group_by(models.ProcessingJob.dataset_id)
        .subquery()
    )

    # Count duplicate records from latest detection results
    duplicate_groups = db.query(
        models.DuplicateGroup
    ).join(
        latest_jobs,
        models.DuplicateGroup.job_id == latest_jobs.c.latest_job_id
    ).all()

    duplicates_detected = sum(
        max(group.duplicate_count - 1, 0)
        for group in duplicate_groups
    )

    # Completed safe merges for owned datasets
    merge_results = (
        db.query(models.MergeResult)
        .join(models.Dataset, models.MergeResult.dataset_id == models.Dataset.id)
        .filter(
            models.Dataset.user_id == current_user.id,
            models.MergeResult.status == "completed",
        )
        .all()
    )

    safe_merges = len(merge_results)

    # Duplicate records removed during completed merges
    records_repaired = sum(
        result.duplicates_removed
        for result in merge_results
    )

    return {
        "total_datasets": total_datasets,
        "duplicates_detected": duplicates_detected,
        "records_repaired": records_repaired,
        "safe_merges": safe_merges
    }


# Create folders to store uploaded and cleaned CSV files
UPLOAD_DIR = str(BASE_DIR / "uploads")
CLEANED_DIR = str(BASE_DIR / "cleaned")
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(CLEANED_DIR, exist_ok=True)


@app.get("/datasets/upload-config")
def get_upload_config(
    _: models.User = Depends(auth.require_active_workspace_user),
):
    return ingestion.get_upload_limits()


@app.get("/datasets/{dataset_id}")
def get_dataset_detail(
    dataset_id: int,
    current_user: models.User = Depends(auth.require_active_workspace_user),
    db: Session = Depends(get_db),
):
    dataset = auth.get_owned_dataset(db, dataset_id, current_user)
    duplicate_count = _get_dataset_duplicate_count(db, dataset.id)
    stored_record_count = (
        db.query(func.count(models.DatasetRecord.id))
        .filter(models.DatasetRecord.dataset_id == dataset.id)
        .scalar()
        or 0
    )
    return _serialize_dataset_summary(
        dataset,
        duplicate_count=duplicate_count,
        stored_record_count=stored_record_count,
    )


@app.get("/datasets/{dataset_id}/preview")
def get_dataset_preview(
    dataset_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    search: str = "",
    current_user: models.User = Depends(auth.require_active_workspace_user),
    db: Session = Depends(get_db),
):
    dataset = auth.get_owned_dataset(db, dataset_id, current_user)
    columns = list(dataset.columns_json or [])

    has_db_records = (
        db.query(models.DatasetRecord.id)
        .filter(models.DatasetRecord.dataset_id == dataset.id)
        .first()
        is not None
    )

    if has_db_records:
        base_query = (
            db.query(models.DatasetRecord)
            .filter(models.DatasetRecord.dataset_id == dataset.id)
            .order_by(models.DatasetRecord.source_row_id.asc())
        )
        search_term = search.strip().lower()

        if not search_term:
            total = base_query.count()
            rows = (
                base_query.offset((page - 1) * page_size)
                .limit(page_size)
                .all()
            )
            if not columns and rows:
                columns = list(rows[0].raw_data.keys())
            records = [
                {"source_row_id": r.source_row_id, "values": r.raw_data}
                for r in rows
            ]
        else:
            offset = (page - 1) * page_size
            end_idx = offset + page_size
            total = 0
            records = []
            for rec in base_query.yield_per(500):
                if not columns:
                    columns = list(rec.raw_data.keys())
                if any(search_term in str(v).lower() for v in rec.raw_data.values()):
                    if offset <= total < end_idx:
                        records.append(
                            {
                                "source_row_id": rec.source_row_id,
                                "values": rec.raw_data,
                            }
                        )
                    total += 1

        total_pages = max(1, (total + page_size - 1) // page_size)
        return {
            "dataset_id": dataset.id,
            "source": "database",
            "preview_available": True,
            "message": None,
            "columns": columns,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
            "records": records,
        }

    if not dataset.stored_file_name:
        return {
            "dataset_id": dataset.id,
            "source": "unavailable",
            "preview_available": False,
            "message": "No stored CSV file is available for this legacy dataset.",
            "columns": columns,
            "total": 0,
            "page": page,
            "page_size": page_size,
            "total_pages": 1,
            "records": [],
        }

    file_path = Path(UPLOAD_DIR) / dataset.stored_file_name
    if not file_path.is_file():
        return {
            "dataset_id": dataset.id,
            "source": "unavailable",
            "preview_available": False,
            "message": "Stored CSV file could not be found on disk.",
            "columns": columns,
            "total": 0,
            "page": page,
            "page_size": page_size,
            "total_pages": 1,
            "records": [],
        }

    return _preview_from_csv_fallback(dataset, file_path, page, page_size, search)


# Upload CSV dataset
@app.post("/datasets/upload")
async def upload_dataset(
    file: UploadFile = File(...),
    current_user: models.User = Depends(auth.require_workspace_write_user),
    db: Session = Depends(get_db)
):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=400,
            detail="Only CSV files are allowed"
        )

    limits = ingestion.get_upload_limits()
    temp_path = None
    final_path = None

    try:
        temp_path, file_size, sha256_hash = await ingestion.stream_upload_to_temp(
            file,
            Path(UPLOAD_DIR),
            limits["max_file_size_bytes"],
            limits["max_file_size_mb"],
        )

        meta = ingestion.validate_csv_file(temp_path, limits["max_rows"])

        import uuid
        safe_filename = f"{uuid.uuid4().hex}.csv"
        final_path = Path(UPLOAD_DIR) / safe_filename

        dataset_name = Path(file.filename).stem[:255] or "dataset"
        dataset = models.Dataset(
            user_id=current_user.id,
            dataset_name=dataset_name,
            file_name=Path(file.filename).name[:255],
            stored_file_name=safe_filename,
            file_size=file_size,
            row_count=meta["row_count"],
            sha256_hash=sha256_hash,
            column_count=meta["column_count"],
            columns_json=meta["columns"],
            delimiter=meta["delimiter"],
            encoding=meta["encoding"],
            status="uploaded",
        )

        db.add(dataset)
        db.flush()

        ingestion.ingest_csv_records_in_chunks(
            db,
            dataset.id,
            temp_path,
            meta["columns"],
            delimiter=meta["delimiter"],
        )

        os.replace(temp_path, final_path)
        temp_path = None

        db.commit()
        db.refresh(dataset)

        return {
            "message": "Dataset uploaded successfully",
            "dataset_id": dataset.id,
            "dataset_name": dataset.dataset_name,
            "file_name": dataset.file_name,
            "file_size": dataset.file_size,
            "row_count": dataset.row_count,
            "column_count": dataset.column_count,
            "columns": dataset.columns_json,
            "sha256_hash": dataset.sha256_hash,
            "status": dataset.status,
        }
    except HTTPException:
        db.rollback()
        if temp_path and temp_path.exists():
            temp_path.unlink(missing_ok=True)
        if final_path and final_path.exists():
            final_path.unlink(missing_ok=True)
        raise
    except Exception:
        db.rollback()
        if temp_path and temp_path.exists():
            temp_path.unlink(missing_ok=True)
        if final_path and final_path.exists():
            final_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=500,
            detail="Could not save dataset information"
        )

# Detect duplicate records in a dataset
@app.post("/datasets/{dataset_id}/detect-duplicates")
def detect_duplicates(
    dataset_id: int,
    current_user: models.User = Depends(auth.require_workspace_write_user),
    db: Session = Depends(get_db)
):
    dataset = auth.get_owned_dataset(db, dataset_id, current_user)

    # Prevent simultaneous requests for the same dataset
    with detection_locks_guard:
     if dataset_id in detection_locks:
        raise HTTPException(
            status_code=409,
            detail="Duplicate detection is already running for this dataset."
        )

        detection_locks[dataset_id] = True

    try:
        if not dataset.stored_file_name:
            raise HTTPException(
                status_code=400,
                detail="Please upload the dataset again"
            )

        # Locate uploaded CSV file
        file_path = os.path.join(
            UPLOAD_DIR,
            dataset.stored_file_name
        )

        if not os.path.exists(file_path):
            raise HTTPException(
                status_code=404,
                detail="Uploaded CSV file not found"
            )

        # Run duplicate detection

        result = run_duplicate_detection(file_path, threshold=80)

        # Create processing job
        job = models.ProcessingJob(
            dataset_id=dataset.id,
            user_id=current_user.id,
            job_type="duplicate_detection",
            status="completed",
            total_records=result["total_records"],
            processed_records=result["total_records"]
        )

        db.add(job)
        db.flush()

        # Store duplicate groups
        for group in result["groups"]:
            duplicate_group = models.DuplicateGroup(
                dataset_id=dataset.id,
                job_id=job.id,
                group_number=group["group_number"],
                row_indices=group["row_indices"],
                duplicate_count=group["duplicate_count"],
                similarity_score=group["similarity_score"],
                status="detected"
            )

            db.add(duplicate_group)
            db.flush()

            group["duplicate_group_id"] = duplicate_group.id

        # Store possible duplicate groups
        for possible_group in result["possible_groups"]:

            possible_duplicate = models.PossibleDuplicate(
                dataset_id=dataset.id,
                job_id=job.id,
                group_number=possible_group["group_number"],
                record_indices=possible_group["record_indices"],
                record1_data=possible_group["records"][0],
                record2_data=possible_group["records"][1],
                similarity_score=possible_group["similarity_score"],
                reason=possible_group["reason"],
                status="pending"
            )

            db.add(possible_duplicate)

        db.commit()

        return {
    "message": "Duplicate detection completed",
    "dataset_id": dataset.id,
    "job_id": job.id,
    "total_records": result["total_records"],
    "duplicate_records": result["duplicate_records"],
    "duplicate_groups": result["duplicate_groups"],
    "groups": result["groups"],
    "possible_duplicate_groups": result["possible_duplicate_groups"],
    "possible_groups": result["possible_groups"]
}

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()

        import traceback
        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail="Duplicate detection failed"
        )

    finally:
         with detection_locks_guard:
            detection_locks.pop(dataset_id, None)

# Get duplicate groups for a dataset
@app.get("/datasets/{dataset_id}/duplicate-groups")
def get_duplicate_groups(
    dataset_id: int,
    current_user: models.User = Depends(auth.require_active_workspace_user),
    db: Session = Depends(get_db)
):
    auth.get_owned_dataset(db, dataset_id, current_user)

    # Find the latest completed duplicate detection job
    latest_job = db.query(models.ProcessingJob).filter(
        models.ProcessingJob.dataset_id == dataset_id,
        models.ProcessingJob.job_type == "duplicate_detection",
        models.ProcessingJob.status == "completed"
    ).order_by(
        models.ProcessingJob.id.desc()
    ).first()

    if not latest_job:
        raise HTTPException(
            status_code=404,
            detail="No completed duplicate detection job found"
        )

    # Retrieve groups from the latest job
    groups = db.query(models.DuplicateGroup).filter(
        models.DuplicateGroup.dataset_id == dataset_id,
        models.DuplicateGroup.job_id == latest_job.id
    ).order_by(
        models.DuplicateGroup.id.asc()
    ).all()

    return {
        "dataset_id": dataset_id,
        "job_id": latest_job.id,
        "total_groups": len(groups),
        "duplicate_records": sum(
            max(group.duplicate_count - 1, 0)
            for group in groups
        ),
        "groups": [
            {
                "duplicate_group_id": group.id,
                "group_number": group.group_number,
                "duplicate_count": group.duplicate_count,
                "similarity_score": group.similarity_score,
                "row_indices": group.row_indices,
                "status": group.status
            }
            for group in groups
        ]
    }

@app.post("/duplicate-groups/{duplicate_group_id}/diagnose")
def diagnose_group(
    duplicate_group_id: int,
    current_user: models.User = Depends(auth.require_workspace_write_user),
    db: Session = Depends(get_db)
):
    group, dataset = auth.get_owned_group(db, duplicate_group_id, current_user)

    if not dataset.stored_file_name:
        raise HTTPException(
            status_code=404,
            detail="Dataset or uploaded file not found"
        )

    file_path = os.path.join(UPLOAD_DIR, dataset.stored_file_name)

    if not os.path.exists(file_path):
        raise HTTPException(
            status_code=404,
            detail="Uploaded CSV file not found"
        )

    try:
        
        
        # Retrieve records using saved row indices
        if group.row_indices is not None:

            df = pd.read_csv(file_path)

            # Convert NaN values to None
            df = df.astype(object).where(pd.notna(df), None)

            row_indices = group.row_indices

            if not row_indices or any(
                index < 0 or index >= len(df)
                for index in row_indices
            ):
                raise HTTPException(
                    status_code=400,
                    detail="Invalid row indices stored for this duplicate group"
                )

            matching_records = df.iloc[row_indices].to_dict(
                orient="records"
            )

        else:
            # Fallback for older duplicate groups
            result = run_duplicate_detection(
                file_path,
                threshold=80
            )

            matching_group = next(
                (
                    item for item in result["groups"]
                    if item["group_number"] == group.group_number
                ),
                None
            )

            if not matching_group:
                raise HTTPException(
                    status_code=404,
                    detail="Duplicate records could not be retrieved"
                )

            matching_records = matching_group["records"]

        # Run diagnostics on all retrieved records
        new_diagnostics = diagnose_duplicate_group(
            matching_records
        )


        # If there are no conflicts, mark the group as reviewed
        if not new_diagnostics:
            db.commit()

            return {
                "message": "No conflicting fields found. Group is ready for safe merge.",
                "duplicate_group_id": group.id,
                "total_conflicts": 0,
                "diagnostics": [],
                "review_status": "approved"
            }

        response_diagnostics = []

        for item in new_diagnostics:
            existing_diagnostics = db.query(
                models.MergeDiagnostic
            ).filter(
                models.MergeDiagnostic.duplicate_group_id == group.id,
                models.MergeDiagnostic.field_name == item["field_name"]
            ).order_by(
                models.MergeDiagnostic.id.desc()
            ).all()

            approved_diagnostics = [
                existing for existing in existing_diagnostics
                if existing.status == "approved"
                and existing.recommended_value is not None
            ]

            if approved_diagnostics:
                diagnostic = approved_diagnostics[0]
            elif existing_diagnostics:
                diagnostic = existing_diagnostics[0]
            else:
                diagnostic = models.MergeDiagnostic(
                    duplicate_group_id=group.id,
                    field_name=item["field_name"],
                    conflicting_values=json.dumps(
                        item["conflicting_values"],
                        default=str
                    ),
                    recommended_value=item["recommended_value"],
                    repair_action=item["repair_action"],
                    status=item["status"]
                )

                db.add(diagnostic)
                db.flush()

            # Remove older duplicate diagnostic records
            for existing in existing_diagnostics:
                if existing.id != diagnostic.id:
                    db.delete(existing)

            # Preserve approved values
            if diagnostic.status != "approved":
                diagnostic.conflicting_values = json.dumps(
                    item["conflicting_values"],
                    default=str
                )
                diagnostic.recommended_value = item["recommended_value"]
                diagnostic.repair_action = item["repair_action"]
                diagnostic.status = item["status"]

            response_diagnostics.append({
                "id": diagnostic.id,
                "field_name": diagnostic.field_name,
                "conflicting_values": json.loads(
                    diagnostic.conflicting_values
                ),
                "recommended_value": diagnostic.recommended_value,
                "repair_action": diagnostic.repair_action,
                "status": diagnostic.status
            })

        db.commit()

        return {
            "message": "Merge diagnostics completed",
            "duplicate_group_id": group.id,
            "total_conflicts": len(response_diagnostics),
            "diagnostics": response_diagnostics
        }

    except HTTPException:
        db.rollback()
        raise

    except Exception as error:
        db.rollback()
        import traceback
        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=f"Merge diagnostics failed: {str(error)}"
        )

@app.post("/duplicate-groups/{duplicate_group_id}/repair")
def repair_group(
    duplicate_group_id: int,
    current_user: models.User = Depends(auth.require_workspace_write_user),
    db: Session = Depends(get_db)
):
    auth.get_owned_group(db, duplicate_group_id, current_user)

    # Find existing diagnostics
    diagnostics = db.query(models.MergeDiagnostic).filter(
        models.MergeDiagnostic.duplicate_group_id == duplicate_group_id,
        models.MergeDiagnostic.status == "pending"
    ).all()

    if not diagnostics:
        raise HTTPException(
            status_code=404,
            detail="No pending diagnostics found"
        )

    repair_suggestions = []

    for diagnostic in diagnostics:

        diagnostic_data = {
            "field_name": diagnostic.field_name,
            "conflicting_values": json.loads(
                diagnostic.conflicting_values
            )
        }

        suggestion = suggest_repair(diagnostic_data)

        diagnostic.recommended_value = (
            str(suggestion["recommended_value"])
            if suggestion["recommended_value"] is not None
            else None
        )

        diagnostic.repair_action = suggestion["repair_action"]
        diagnostic.status = suggestion["status"]

        repair_suggestions.append(suggestion)

    db.commit()

    return {
        "message": "Automated repair suggestions generated",
        "duplicate_group_id": duplicate_group_id,
        "suggestions": repair_suggestions
    }
@app.post("/duplicate-groups/{duplicate_group_id}/merge")
def merge_group(
    duplicate_group_id: int,
    current_user: models.User = Depends(auth.require_workspace_write_user),
    db: Session = Depends(get_db)
):
    group, dataset = auth.get_owned_group(db, duplicate_group_id, current_user)

    # Retrieve the original duplicate records
    file_path = os.path.join(
        UPLOAD_DIR,
        dataset.stored_file_name
    )

    result = run_duplicate_detection(file_path, threshold=80)

    matching_group = next(
        (
            item for item in result["groups"]
            if item["group_number"] == group.group_number
        ),
        None
    )

    if not matching_group:
        raise HTTPException(
            status_code=404,
            detail="Duplicate records not found"
        )

    # Retrieve diagnostics
    diagnostics = db.query(models.MergeDiagnostic).filter(
        models.MergeDiagnostic.duplicate_group_id == group.id
    ).all()

    try:
        merged_record = safe_merge_records(
            matching_group["records"],
            diagnostics
        )
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )

    return {
        "message": "Safe merge completed",
        "duplicate_group_id": group.id,
        "merged_record": merged_record
    }
@app.put("/diagnostics/{diagnostic_id}/approve")
def approve_diagnostic(
    diagnostic_id: int,
    approved_value: str,
    current_user: models.User = Depends(auth.require_workspace_write_user),
    db: Session = Depends(get_db)
):
    diagnostic, _group, _dataset = auth.get_owned_diagnostic(
        db, diagnostic_id, current_user
    )

    values = json.loads(diagnostic.conflicting_values)

    matched_value = None

    for value in values:
        try:
            detected_number = Decimal(str(value).strip())
            selected_number = Decimal(str(approved_value).strip())

            if detected_number == selected_number:
                matched_value = value
                break

        except (InvalidOperation, ValueError):
            if str(value).strip() == str(approved_value).strip():
                matched_value = value
                break

    if matched_value is None:
        raise HTTPException(
            status_code=400,
            detail="Approved value must be one of the detected values"
        )

    diagnostic.recommended_value = str(approved_value).strip()
    diagnostic.repair_action = "manually_approved"
    diagnostic.status = "approved"

    db.commit()

    return {
        "message": "Diagnostic approved successfully",
        "diagnostic_id": diagnostic.id,
        "field_name": diagnostic.field_name,
        "approved_value": diagnostic.recommended_value,
        "status": diagnostic.status
    }

@app.post("/datasets/{dataset_id}/generate-cleaned")
def generate_cleaned(
    dataset_id: int,
    current_user: models.User = Depends(auth.require_workspace_write_user),
    db: Session = Depends(get_db)
):
    # 1. Find owned dataset
    dataset = auth.get_owned_dataset(db, dataset_id, current_user)

    if not dataset.stored_file_name:
        raise HTTPException(status_code=400, detail="Dataset file not found")

    file_path = os.path.join(UPLOAD_DIR, dataset.stored_file_name)

    if not os.path.exists(file_path):
        raise HTTPException(
            status_code=404,
            detail="Uploaded CSV file not found"
        )

    try:
        # 2. Find the latest duplicate detection job
        detection_job = db.query(models.ProcessingJob).filter(
            models.ProcessingJob.dataset_id == dataset_id,
            models.ProcessingJob.job_type == "duplicate_detection"
        ).order_by(
            models.ProcessingJob.id.desc()
        ).first()

        if not detection_job:
            raise HTTPException(
                status_code=400,
                detail="Please run duplicate detection first."
            )

        # 3. Get groups saved under that detection job
        database_groups = db.query(models.DuplicateGroup).filter(
            
            models.DuplicateGroup.dataset_id == dataset_id,
            models.DuplicateGroup.job_id == detection_job.id
        ).order_by(
            models.DuplicateGroup.id.asc()
        ).all()
        print("LATEST DETECTION JOB:", detection_job.id)

        for group in database_groups:
            print(
                "GROUP ID:", group.id,
                "GROUP NUMBER:", group.group_number,
                "ROW INDICES:", group.row_indices
            )

        if not database_groups:
            raise HTTPException(
                status_code=400,
                detail="No duplicate groups found."
            )

        # 4. Read original CSV
        df = pd.read_csv(file_path)

        approved_groups = []
        merged_records = []

        for group in database_groups:

            if not group.row_indices:
                raise HTTPException(
                    status_code=400,
                    detail=f"Row indices missing for group {group.id}."
                )

            row_indices = group.row_indices

            # Get original records using saved row indices
            records = df.iloc[row_indices].to_dict("records")

            # Get diagnostics for this database group
            diagnostics = db.query(
                models.MergeDiagnostic
            ).filter(
                models.MergeDiagnostic.duplicate_group_id == group.id
            ).all()

            # If conflicts exist, every diagnostic must be approved
            if diagnostics:
                if not all(
                    item.status == "approved"
                    and item.recommended_value is not None
                    for item in diagnostics
                ):
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Group {group.id} has pending or "
                            "unapproved diagnostics."
                        )
                    )

                merged_record = safe_merge_records(
                    records,
                    diagnostics
                )

            else:
                # No conflicts: preserve the first record
                merged_record = records[0].copy()

            approved_groups.append({
                "group_number": group.group_number,
                "row_indices": row_indices
            })

            merged_records.append(merged_record)

        # 5. Generate cleaned dataset using saved groups
        cleaned_df = generate_cleaned_dataset(
            file_path,
            approved_groups,
            merged_records
        )

        # 6. Save cleaned CSV
        cleaned_dir = CLEANED_DIR
        os.makedirs(cleaned_dir, exist_ok=True)

        cleaned_filename = f"cleaned_dataset_{dataset_id}.csv"

        cleaned_path = os.path.join(
            cleaned_dir,
            cleaned_filename
        )

        cleaned_df.to_csv(cleaned_path, index=False)

        print("GENERATED FILE:", os.path.abspath(cleaned_path))
        print("GENERATED ROW COUNT:", len(pd.read_csv(cleaned_path)))
        print("GENERATED CUSTOMER IDs:", pd.read_csv(cleaned_path)["customer_id"].tolist())

        # 7. Create processing job
        merge_job = models.ProcessingJob(
            dataset_id=dataset_id,
            user_id=current_user.id,
            job_type="safe_merge",
            status="completed",
            total_records=len(df),
            processed_records=len(df)
        )

        db.add(merge_job)
        db.flush()

        # 8. Calculate removed duplicate records
        duplicates_removed = sum(
            len(group["row_indices"]) - 1
            for group in approved_groups
        )

        # 9. Save merge results
        merge_result = models.MergeResult(
            dataset_id=dataset_id,
            job_id=merge_job.id,
            total_records=len(df),
            merged_records=len(cleaned_df),
            duplicates_removed=duplicates_removed,
            status="completed"
        )

        db.add(merge_result)
        db.commit()
        db.refresh(merge_result)

        # 10. Return response
        return {
            "message": "Cleaned dataset generated successfully",
            "dataset_id": dataset_id,
            "job_id": merge_job.id,
            "original_records": len(df),
            "cleaned_records": len(cleaned_df),
            "duplicates_removed": duplicates_removed,
            "file_name": cleaned_filename,
            "status": "completed"
        }

    except HTTPException:
        db.rollback()
        raise

    except Exception as error:
        db.rollback()

        import traceback
        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=f"Cleaned dataset generation failed: {str(error)}"
        )

@app.post("/datasets/{dataset_id}/generate-cleaned-bulk")
def generate_cleaned_bulk(
    dataset_id: int,
    current_user: models.User = Depends(auth.require_workspace_write_user),
    db: Session = Depends(get_db)
):
    import tempfile

    dataset = auth.get_owned_dataset(db, dataset_id, current_user)

    if not dataset.stored_file_name:
        raise HTTPException(
            status_code=404,
            detail="Dataset or uploaded file not found"
        )

    file_path = os.path.join(
        UPLOAD_DIR, dataset.stored_file_name
    )

    if not os.path.exists(file_path):
        raise HTTPException(
            status_code=404,
            detail="Uploaded CSV file not found"
        )

    try:
        latest_job = db.query(models.ProcessingJob).filter(
            models.ProcessingJob.dataset_id == dataset_id,
            models.ProcessingJob.job_type == "duplicate_detection",
            models.ProcessingJob.status == "completed"
        ).order_by(
            models.ProcessingJob.id.desc()
        ).first()

        if not latest_job:
            raise HTTPException(
                status_code=400,
                detail="Run duplicate detection first"
            )

        groups = db.query(models.DuplicateGroup).filter(
            models.DuplicateGroup.dataset_id == dataset_id,
            models.DuplicateGroup.job_id == latest_job.id
        ).order_by(
            models.DuplicateGroup.id.asc()
        ).all()

        if not groups:
            raise HTTPException(
                status_code=400,
                detail="No duplicate groups found"
            )

        df = pd.read_csv(
            file_path,
            dtype=str,
            keep_default_na=False
        )

        # Validate groups and prevent overlapping row indices
        row_to_group = {}
        duplicate_rows_removed = 0

        for group in groups:
            indices = group.row_indices or []

            if len(indices) < 2:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid group {group.id}"
                )

            for index in indices:
                if index < 0 or index >= len(df):
                    raise HTTPException(
                        status_code=400,
                        detail=f"Invalid row index in group {group.id}"
                    )

                if index in row_to_group:
                    raise HTTPException(
                        status_code=400,
                        detail="Overlapping duplicate groups found"
                    )

                row_to_group[index] = group.id

            duplicate_rows_removed += len(indices) - 1

        # Merge using majority non-empty value.
        # If values tie, retain the value from the first record.
        def merge_records(records):
            merged = {}

            for column in df.columns:
                values = [
                    str(record.get(column, "")).strip()
                    for record in records
                ]

                non_empty = [v for v in values if v]

                if not non_empty:
                    merged[column] = ""
                    continue

                if column == "record_id":
                    merged[column] = non_empty[0]
                    continue

                counts = {}
                for value in non_empty:
                    counts[value] = counts.get(value, 0) + 1

                best_count = max(counts.values())

                merged[column] = next(
                    value for value in non_empty
                    if counts[value] == best_count
                )

            return merged

        # Build merged rows while preserving original row order
        output_records = []
        processed_indices = set()

        for index in range(len(df)):

            if index in processed_indices:
                continue

            if index not in row_to_group:
                output_records.append(
                    df.iloc[index].to_dict()
                )
                processed_indices.add(index)
                continue

            group = next(
                g for g in groups
                if g.id == row_to_group[index]
            )

            indices = group.row_indices

            records = [
                df.iloc[i].to_dict()
                for i in indices
            ]

            output_records.append(
                merge_records(records)
            )

            processed_indices.update(indices)

        cleaned_df = pd.DataFrame(
            output_records,
            columns=df.columns
        )

        if len(cleaned_df) != len(df) - duplicate_rows_removed:
            raise HTTPException(
                status_code=500,
                detail="Output row count validation failed"
            )

        # Write to a temporary file before replacing the output
        cleaned_dir = CLEANED_DIR
        os.makedirs(cleaned_dir, exist_ok=True)

        cleaned_filename = f"cleaned_dataset_{dataset_id}.csv"
        cleaned_path = os.path.join(
            cleaned_dir, cleaned_filename
        )

        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".csv",
            dir=cleaned_dir,
            delete=False,
            encoding="utf-8",
            newline=""
        ) as temp_file:
            temp_path = temp_file.name
            cleaned_df.to_csv(temp_file, index=False)

        os.replace(temp_path, cleaned_path)

        # Save merge history
        merge_job = models.ProcessingJob(
            dataset_id=dataset_id,
            user_id=current_user.id,
            job_type="safe_merge",
            status="completed",
            total_records=len(df),
            processed_records=len(df)
        )

        db.add(merge_job)
        db.flush()

        merge_result = models.MergeResult(
            dataset_id=dataset_id,
            job_id=merge_job.id,
            total_records=len(df),
            merged_records=len(cleaned_df),
            duplicates_removed=duplicate_rows_removed,
            status="completed"
        )

        db.add(merge_result)
        db.commit()

        return {
            "message": "Bulk cleaned dataset generated successfully",
            "dataset_id": dataset_id,
            "job_id": merge_job.id,
            "duplicate_detection_job_id": latest_job.id,
            "total_duplicate_groups": len(groups),
            "original_records": len(df),
            "cleaned_records": len(cleaned_df),
            "duplicates_removed": duplicate_rows_removed,
            "merge_policy": "Most frequent non-empty value; first-seen value if tied",
            "file_name": cleaned_filename,
            "status": "completed"
        }

    except HTTPException:
        db.rollback()
        raise

    except Exception as error:
        db.rollback()
        import traceback
        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=f"Bulk merge failed: {str(error)}"
        )


@app.get("/datasets/{dataset_id}/download-cleaned")
def download_cleaned(
    dataset_id: int,
    current_user: models.User = Depends(auth.require_active_workspace_user),
    db: Session = Depends(get_db)
):
    # Check ownership of dataset
    auth.get_owned_dataset(db, dataset_id, current_user)

    # Locate cleaned CSV
    cleaned_path = os.path.join(
        CLEANED_DIR,
        f"cleaned_dataset_{dataset_id}.csv"
    )

    if not os.path.exists(cleaned_path):
        raise HTTPException(
            status_code=404,
            detail="Cleaned dataset not found"
        )

    # Return downloadable CSV
    return FileResponse(
        path=cleaned_path,
        filename=f"cleaned_dataset_{dataset_id}.csv",
        media_type="text/csv"
    )
    print("DOWNLOADING FILE:", os.path.abspath(cleaned_path))
    print("DOWNLOADED ROW COUNT:", len(pd.read_csv(cleaned_path)))
    print("DOWNLOADED CUSTOMER IDs:", pd.read_csv(cleaned_path)["customer_id"].tolist())
@app.get("/datasets/{dataset_id}/merge-results")
def get_merge_results(
    dataset_id: int,
    current_user: models.User = Depends(auth.require_active_workspace_user),
    db: Session = Depends(get_db)
):
    # Check ownership of dataset
    auth.get_owned_dataset(db, dataset_id, current_user)

    # Retrieve merge results
    results = db.query(models.MergeResult).filter(
        models.MergeResult.dataset_id == dataset_id
    ).order_by(
        models.MergeResult.created_at.desc()
    ).all()

    return {
        "dataset_id": dataset_id,
        "total_merge_operations": len(results),
        "results": [
            {
                "id": item.id,
                "job_id": item.job_id,
                "total_records": item.total_records,
                "merged_records": item.merged_records,
                "duplicates_removed": item.duplicates_removed,
                "status": item.status,
                "created_at": item.created_at
            }
            for item in results
        ]
    }
@app.get("/datasets/{dataset_id}/processing-history")
def get_processing_history(
    dataset_id: int,
    current_user: models.User = Depends(auth.require_active_workspace_user),
    db: Session = Depends(get_db)
):
    auth.get_owned_dataset(db, dataset_id, current_user)

    jobs = db.query(models.ProcessingJob).filter(
        models.ProcessingJob.dataset_id == dataset_id
    ).order_by(
        models.ProcessingJob.created_at.desc()
    ).all()

    return {
        "dataset_id": dataset_id,
        "total_jobs": len(jobs),
        "history": [
            {
                "job_id": job.id,
                "job_type": job.job_type,
                "status": job.status,
                "total_records": job.total_records,
                "processed_records": job.processed_records,
                "created_at": job.created_at
            }
            for job in jobs
        ]
    }
# Analyze dataset structure dynamically
@app.get("/datasets/{dataset_id}/structure")
def get_dataset_structure(
    dataset_id: int,
    current_user: models.User = Depends(auth.require_active_workspace_user),
    db: Session = Depends(get_db)
):
    dataset = auth.get_owned_dataset(db, dataset_id, current_user)

    if not dataset.stored_file_name:
        raise HTTPException(
            status_code=404,
            detail="Dataset file not found"
        )

    file_path = os.path.join(
        UPLOAD_DIR,
        dataset.stored_file_name
    )

    if not os.path.exists(file_path):
        raise HTTPException(
            status_code=404,
            detail="Uploaded CSV file not found"
        )

    try:
        result = analyze_dataset_structure(file_path)

        return {
            "message": "Dataset structure analyzed successfully",
            "dataset_id": dataset_id,
            "dataset_name": dataset.dataset_name,
            **result
        }

    except Exception as error:
        raise HTTPException(
            status_code=400,
            detail=f"Dataset analysis failed: {str(error)}"
        )

@app.get("/datasets/{dataset_id}/quality-report")
def get_quality_report(
    dataset_id: int,
    current_user: models.User = Depends(auth.require_active_workspace_user),
    db: Session = Depends(get_db)
):
    dataset = auth.get_owned_dataset(db, dataset_id, current_user)

    if not dataset.stored_file_name:
        raise HTTPException(
            status_code=404,
            detail="Dataset file not found"
        )

    try:
        file_path = get_quality_file_path(dataset)
        report = generate_quality_report(file_path)

        return {
            "message": "Data quality report generated successfully",
            "dataset_id": dataset_id,
            "dataset_name": dataset.dataset_name,
            "analyzed_file": os.path.basename(file_path),
            **report
        }

    except HTTPException:
        raise

    except Exception as error:
        raise HTTPException(
            status_code=400,
            detail=f"Quality report generation failed: {str(error)}"
        )


@app.get("/datasets/{dataset_id}/quality-report/pdf")
def download_quality_report_pdf(
    dataset_id: int,
    current_user: models.User = Depends(auth.require_active_workspace_user),
    db: Session = Depends(get_db)
):
    dataset = auth.get_owned_dataset(db, dataset_id, current_user)

    if not dataset.stored_file_name:
        raise HTTPException(
            status_code=404,
            detail="Dataset file not found"
        )

    try:
        file_path = get_quality_file_path(dataset)
        report = generate_quality_report(file_path)

        pdf_buffer = generate_quality_pdf(
            report,
            dataset.dataset_name
        )

        return StreamingResponse(
            pdf_buffer,
            media_type="application/pdf",
            headers={
                "Content-Disposition":
                f'attachment; filename="{dataset.dataset_name}_quality_report.pdf"'
            }
        )

    except HTTPException:
        raise

    except Exception as error:
        raise HTTPException(
            status_code=400,
            detail=f"PDF generation failed: {str(error)}"
        )

def get_quality_file_path(dataset):
    # Prefer the manually corrected dataset
    repaired_path = os.path.join(
        CLEANED_DIR,
        f"quality_repaired_dataset_{dataset.id}.csv"
    )

    if os.path.exists(repaired_path):
        return repaired_path

    # Otherwise use the safe-merged dataset
    cleaned_path = os.path.join(
        CLEANED_DIR,
        f"cleaned_dataset_{dataset.id}.csv"
    )

    if os.path.exists(cleaned_path):
        return cleaned_path

    # Otherwise use the original uploaded dataset
    original_path = os.path.join(
        UPLOAD_DIR,
        dataset.stored_file_name
    )

    if os.path.exists(original_path):
        return original_path

    raise HTTPException(
        status_code=404,
        detail="Dataset file not found"
    )

# Get dataset records for manual quality correction
@app.get("/datasets/{dataset_id}/quality-records")
def get_quality_records(
    dataset_id: int,
    current_user: models.User = Depends(auth.require_active_workspace_user),
    db: Session = Depends(get_db)
):
    dataset = auth.get_owned_dataset(db, dataset_id, current_user)

    try:
        file_path = get_quality_file_path(dataset)

        df = pd.read_csv(
            file_path,
            dtype=str,
            keep_default_na=False
        )

        records = []

        for index, row in df.iterrows():
            records.append({
                "row_index": int(index),
                "values": row.to_dict()
            })

        return {
            "dataset_id": dataset_id,
            "columns": df.columns.tolist(),
            "total_records": len(df),
            "records": records
        }

    except HTTPException:
        raise

    except Exception as error:
        raise HTTPException(
            status_code=400,
            detail=f"Could not retrieve dataset records: {str(error)}"
        )


# Save manually corrected values
@app.put("/datasets/{dataset_id}/quality-records/{row_index}")
def update_quality_record(
    dataset_id: int,
    row_index: int,
    values: dict = Body(..., embed=True),
    current_user: models.User = Depends(auth.require_workspace_write_user),
    db: Session = Depends(get_db)
):
    dataset = auth.get_owned_dataset(db, dataset_id, current_user)

    try:
        source_path = get_quality_file_path(dataset)

        df = pd.read_csv(
            source_path,
            dtype=str,
            keep_default_na=False
        )

        if row_index < 0 or row_index >= len(df):
            raise HTTPException(
                status_code=404,
                detail="Record not found"
            )

        # Only update columns that exist in the CSV
        for column, value in values.items():

            if column not in df.columns:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid column: {column}"
                )

            df.at[row_index, column] = str(value).strip()

        # Save corrections separately
        cleaned_dir = CLEANED_DIR
        os.makedirs(cleaned_dir, exist_ok=True)

        repaired_path = os.path.join(
            cleaned_dir,
            f"quality_repaired_dataset_{dataset_id}.csv"
        )

        df.to_csv(repaired_path, index=False)

        return {
            "message": "Record updated successfully",
            "dataset_id": dataset_id,
            "row_index": row_index,
            "updated_values": values,
            "file_name": os.path.basename(repaired_path)
        }

    except HTTPException:
        raise

    except Exception as error:
        raise HTTPException(
            status_code=400,
            detail=f"Could not update record: {str(error)}"
        )

# Download manually corrected quality dataset

# Download manually corrected quality dataset
@app.get("/datasets/{dataset_id}/download-quality-csv")
def download_quality_csv(
    dataset_id: int,
    current_user: models.User = Depends(auth.require_active_workspace_user),
    db: Session = Depends(get_db)
):
    auth.get_owned_dataset(db, dataset_id, current_user)

    repaired_path = os.path.join(
        CLEANED_DIR,
        f"quality_repaired_dataset_{dataset_id}.csv"
    )

    if not os.path.exists(repaired_path):
        raise HTTPException(
            status_code=404,
            detail="Corrected dataset not found"
        )

    return FileResponse(
        path=repaired_path,
        filename=f"quality_repaired_dataset_{dataset_id}.csv",
        media_type="text/csv"
    )

@app.put("/possible-duplicates/{possible_duplicate_id}/review")
def review_possible_duplicate(
    possible_duplicate_id: int,
    action: str = Body(..., embed=True),
    current_user: models.User = Depends(auth.require_workspace_write_user),
    db: Session = Depends(get_db)
):
    possible_duplicate, _dataset = auth.get_owned_possible_duplicate(
        db, possible_duplicate_id, current_user
    )

    action = action.strip().lower()

    if action not in ["accept", "reject"]:
        raise HTTPException(
            status_code=400,
            detail="Action must be 'accept' or 'reject'"
        )

    if possible_duplicate.status != "pending":
        raise HTTPException(
            status_code=409,
            detail=f"This candidate has already been reviewed: {possible_duplicate.status}"
        )

    try:
        merge_group = None

        if action == "accept":

            candidate_indices = set(
                possible_duplicate.record_indices
            )

            # Find existing groups from the same detection job
            existing_groups = db.query(
                models.DuplicateGroup
            ).filter(
                models.DuplicateGroup.dataset_id == possible_duplicate.dataset_id,
                models.DuplicateGroup.job_id == possible_duplicate.job_id
            ).all()

            # Find groups that overlap with this candidate
            matching_groups = [
                group for group in existing_groups
                if group.row_indices
                and candidate_indices.intersection(group.row_indices)
            ]

            # Do not combine multiple existing groups automatically
            if len(matching_groups) > 1:
                raise HTTPException(
                    status_code=409,
                    detail="This candidate overlaps multiple duplicate groups. Manual resolution is required."
                )

            if len(matching_groups) == 1:

                merge_group = matching_groups[0]

                # Add candidate records to the existing group
                updated_indices = sorted(
                    set(merge_group.row_indices).union(candidate_indices)
                )

                merge_group.row_indices = updated_indices
                merge_group.duplicate_count = len(updated_indices)

            else:

                # Create a new group if there is no overlap
                highest_group = db.query(
                    models.DuplicateGroup
                ).filter(
                    models.DuplicateGroup.dataset_id == possible_duplicate.dataset_id,
                    models.DuplicateGroup.job_id == possible_duplicate.job_id
                ).order_by(
                    models.DuplicateGroup.group_number.desc()
                ).first()

                next_group_number = (
                    highest_group.group_number + 1
                    if highest_group else 1
                )

                merge_group = models.DuplicateGroup(
                    dataset_id=possible_duplicate.dataset_id,
                    job_id=possible_duplicate.job_id,
                    group_number=next_group_number,
                    duplicate_count=len(candidate_indices),
                    similarity_score=possible_duplicate.similarity_score,
                    status="detected",
                    row_indices=sorted(candidate_indices),
                    source_possible_duplicate_id=possible_duplicate.id
                )

                db.add(merge_group)

            possible_duplicate.status = "accepted"

        else:
            possible_duplicate.status = "rejected"

        possible_duplicate.reviewed_at = datetime.now(timezone.utc)

        db.commit()

        db.refresh(possible_duplicate)

        if merge_group:
            db.refresh(merge_group)

        return {
            "message": f"Possible duplicate {action}ed successfully",
            "possible_duplicate_id": possible_duplicate.id,
            "status": possible_duplicate.status,
            "merge_group_id": merge_group.id if merge_group else None,
            "merge_group_number": merge_group.group_number if merge_group else None,
            "row_indices": merge_group.row_indices if merge_group else None,
            "reviewed_at": possible_duplicate.reviewed_at
        }

    except HTTPException:
        db.rollback()
        raise

    except Exception as error:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Review failed: {str(error)}"
        )
