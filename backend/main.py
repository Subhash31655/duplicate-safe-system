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
import os
import csv
from fastapi import UploadFile, File, HTTPException, Body
from fastapi import FastAPI, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func
from sqlalchemy import func
from duplicate_detection import detect_duplicates as run_duplicate_detection
from database import SessionLocal
from fastapi.responses import StreamingResponse
from quality_pdf import generate_quality_pdf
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

# Database session
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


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


# Get all datasets
@app.get("/datasets")
def get_datasets(db: Session = Depends(get_db)):
    datasets = db.query(models.Dataset).all()

    return datasets

# Get duplicate counts for all datasets
@app.get("/datasets/duplicate-counts")
def get_dataset_duplicate_counts(
    db: Session = Depends(get_db)
):
    datasets = db.query(models.Dataset).all()

    results = []

    for dataset in datasets:

        # Get the latest completed duplicate detection job
        latest_job = db.query(models.ProcessingJob).filter(
            models.ProcessingJob.dataset_id == dataset.id,
            models.ProcessingJob.job_type == "duplicate_detection",
            models.ProcessingJob.status == "completed"
        ).order_by(
            models.ProcessingJob.id.desc()
        ).first()

        duplicate_count = 0

        if latest_job:
            groups = db.query(models.DuplicateGroup).filter(
                models.DuplicateGroup.dataset_id == dataset.id,
                models.DuplicateGroup.job_id == latest_job.id
            ).all()

            duplicate_count = sum(
                max(group.duplicate_count - 1, 0)
                for group in groups
            )

        results.append({
            "dataset_id": dataset.id,
            "duplicate_count": duplicate_count
        })

    return results


# Dashboard statistics
@app.get("/dashboard/stats")
def get_dashboard_stats(db: Session = Depends(get_db)):

    # Total uploaded datasets
    total_datasets = db.query(models.Dataset).count()

    # Latest duplicate detection job for each dataset
    latest_jobs = (
        db.query(
            models.ProcessingJob.dataset_id,
            func.max(models.ProcessingJob.id).label("latest_job_id")
        )
        .filter(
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

    # Completed safe merges
    merge_results = db.query(
        models.MergeResult
    ).filter(
        models.MergeResult.status == "completed"
    ).all()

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

# Dashboard statistics
@app.get("/dashboard/stats")
def get_dashboard_stats(db: Session = Depends(get_db)):

    # 1. Total uploaded datasets
    total_datasets = db.query(
        models.Dataset
    ).count()

    # 2. Get the latest duplicate detection job for each dataset
    latest_jobs = (
        db.query(
            models.ProcessingJob.dataset_id,
            func.max(models.ProcessingJob.id).label("latest_job_id")
        )
        .filter(
            models.ProcessingJob.job_type == "duplicate_detection",
            models.ProcessingJob.status == "completed"
        )
        .group_by(models.ProcessingJob.dataset_id)
        .subquery()
    )

    latest_duplicate_groups = db.query(
        models.DuplicateGroup
    ).join(
        latest_jobs,
        models.DuplicateGroup.job_id == latest_jobs.c.latest_job_id
    ).all()

    duplicates_detected = sum(
        max(group.duplicate_count - 1, 0)
        for group in latest_duplicate_groups
    )

    # 3. Completed safe merge results
    completed_merges = db.query(
        models.MergeResult
    ).filter(
        models.MergeResult.status == "completed"
    ).all()

    safe_merges = len(completed_merges)

    # Number of duplicate records removed in completed merges
    records_repaired = sum(
        result.duplicates_removed
        for result in completed_merges
    )

    return {
        "total_datasets": total_datasets,
        "duplicates_detected": duplicates_detected,
        "records_repaired": records_repaired,
        "safe_merges": safe_merges
    }


# Create folder to store uploaded CSV files
UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)


# Upload CSV dataset
@app.post("/datasets/upload")
async def upload_dataset(
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    # Validate CSV file
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=400,
            detail="Only CSV files are allowed"
        )

    # Read uploaded file
    content = await file.read()

    # Check file size (10 MB maximum)
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(
            status_code=400,
            detail="File size must not exceed 10 MB"
        )

    # Count CSV records
    try:
        text_content = content.decode("utf-8-sig")
        reader = csv.reader(text_content.splitlines())
        rows = list(reader)

        if not rows:
            raise ValueError("CSV file is empty")

        row_count = max(len(rows) - 1, 0)

    except (UnicodeDecodeError, csv.Error, ValueError):
        raise HTTPException(
            status_code=400,
            detail="Invalid or empty CSV file"
        )

    # Generate a unique filename
    import uuid
    safe_filename = f"{uuid.uuid4().hex}.csv"
    file_path = os.path.join(UPLOAD_DIR, safe_filename)

    # Save file
    with open(file_path, "wb") as f:
        f.write(content)

    # Save dataset information in PostgreSQL
    dataset = models.Dataset(
    dataset_name=file.filename.rsplit(".", 1)[0],
    file_name=file.filename,
    stored_file_name=safe_filename,
    file_size=len(content),
    row_count=row_count,
    status="uploaded"
)

    try:
        db.add(dataset)
        db.commit()
        db.refresh(dataset)
    except Exception:
        db.rollback()
        os.remove(file_path)
        raise HTTPException(
            status_code=500,
            detail="Could not save dataset information"
        )

    return {
        "message": "Dataset uploaded successfully",
        "dataset_id": dataset.id,
        "file_name": dataset.file_name,
        "row_count": dataset.row_count,
        "status": dataset.status
    }

# Detect duplicate records in a dataset
@app.post("/datasets/{dataset_id}/detect-duplicates")
def detect_duplicates(
    dataset_id: int,
    db: Session = Depends(get_db)
):
    # Prevent simultaneous requests for the same dataset
    # Prevent simultaneous requests for the same dataset
    with detection_locks_guard:
     if dataset_id in detection_locks:
        raise HTTPException(
            status_code=409,
            detail="Duplicate detection is already running for this dataset."
        )

        detection_locks[dataset_id] = True

    try:
        # Find dataset in PostgreSQL
        dataset = db.query(models.Dataset).filter(
            models.Dataset.id == dataset_id
        ).first()

        if not dataset:
            raise HTTPException(
                status_code=404,
                detail="Dataset not found"
            )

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
    db: Session = Depends(get_db)
):
    # Check whether dataset exists
    dataset = db.query(models.Dataset).filter(
        models.Dataset.id == dataset_id
    ).first()

    if not dataset:
        raise HTTPException(
            status_code=404,
            detail="Dataset not found"
        )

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
    db: Session = Depends(get_db)
):
    group = db.query(models.DuplicateGroup).filter(
        models.DuplicateGroup.id == duplicate_group_id
    ).first()

    if not group:
        raise HTTPException(status_code=404, detail="Duplicate group not found")

    job = db.query(models.ProcessingJob).filter(
        models.ProcessingJob.id == group.job_id
    ).first()

    if not job:
        raise HTTPException(status_code=404, detail="Processing job not found")

    dataset = db.query(models.Dataset).filter(
        models.Dataset.id == job.dataset_id
    ).first()

    if not dataset or not dataset.stored_file_name:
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
    db: Session = Depends(get_db)
):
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
    db: Session = Depends(get_db)
):
    # Find the duplicate group
    group = db.query(models.DuplicateGroup).filter(
        models.DuplicateGroup.id == duplicate_group_id
    ).first()

    if not group:
        raise HTTPException(
            status_code=404,
            detail="Duplicate group not found"
        )

    # Find related job and dataset
    job = db.query(models.ProcessingJob).filter(
        models.ProcessingJob.id == group.job_id
    ).first()

    dataset = db.query(models.Dataset).filter(
        models.Dataset.id == job.dataset_id
    ).first()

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
    db: Session = Depends(get_db)
):
    diagnostic = db.query(models.MergeDiagnostic).filter(
        models.MergeDiagnostic.id == diagnostic_id
    ).first()

    if not diagnostic:
        raise HTTPException(
            status_code=404,
            detail="Diagnostic not found"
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
    db: Session = Depends(get_db)
):
    # 1. Find dataset
    dataset = db.query(models.Dataset).filter(
        models.Dataset.id == dataset_id
    ).first()

    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")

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
        cleaned_dir = "cleaned"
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
    db: Session = Depends(get_db)
):
    import tempfile

    dataset = db.query(models.Dataset).filter(
        models.Dataset.id == dataset_id
    ).first()

    if not dataset or not dataset.stored_file_name:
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
        cleaned_dir = "cleaned"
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
    db: Session = Depends(get_db)
):
    # Check whether dataset exists
    dataset = db.query(models.Dataset).filter(
        models.Dataset.id == dataset_id
    ).first()

    if not dataset:
        raise HTTPException(
            status_code=404,
            detail="Dataset not found"
        )

    # Locate cleaned CSV
    cleaned_path = os.path.join(
        "cleaned",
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
    db: Session = Depends(get_db)
):
    # Check whether dataset exists
    dataset = db.query(models.Dataset).filter(
        models.Dataset.id == dataset_id
    ).first()

    if not dataset:
        raise HTTPException(
            status_code=404,
            detail="Dataset not found"
        )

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
    db: Session = Depends(get_db)
):
    dataset = db.query(models.Dataset).filter(
        models.Dataset.id == dataset_id
    ).first()

    if not dataset:
        raise HTTPException(
            status_code=404,
            detail="Dataset not found"
        )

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
    db: Session = Depends(get_db)
):
    # Find dataset
    dataset = db.query(models.Dataset).filter(
        models.Dataset.id == dataset_id
    ).first()

    if not dataset:
        raise HTTPException(
            status_code=404,
            detail="Dataset not found"
        )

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
    db: Session = Depends(get_db)
):
    dataset = db.query(models.Dataset).filter(
        models.Dataset.id == dataset_id
    ).first()

    if not dataset:
        raise HTTPException(
            status_code=404,
            detail="Dataset not found"
        )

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
    db: Session = Depends(get_db)
):
    dataset = db.query(models.Dataset).filter(
        models.Dataset.id == dataset_id
    ).first()

    if not dataset:
        raise HTTPException(
            status_code=404,
            detail="Dataset not found"
        )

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
        "cleaned",
        f"quality_repaired_dataset_{dataset.id}.csv"
    )

    if os.path.exists(repaired_path):
        return repaired_path

    # Otherwise use the safe-merged dataset
    cleaned_path = os.path.join(
        "cleaned",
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
    db: Session = Depends(get_db)
):
    dataset = db.query(models.Dataset).filter(
        models.Dataset.id == dataset_id
    ).first()

    if not dataset:
        raise HTTPException(
            status_code=404,
            detail="Dataset not found"
        )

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
    db: Session = Depends(get_db)
):
    dataset = db.query(models.Dataset).filter(
        models.Dataset.id == dataset_id
    ).first()

    if not dataset:
        raise HTTPException(
            status_code=404,
            detail="Dataset not found"
        )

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
        cleaned_dir = "cleaned"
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
    db: Session = Depends(get_db)
):
    dataset = db.query(models.Dataset).filter(
        models.Dataset.id == dataset_id
    ).first()

    if not dataset:
        raise HTTPException(
            status_code=404,
            detail="Dataset not found"
        )

    repaired_path = os.path.join(
        "cleaned",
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
    db: Session = Depends(get_db)
):
    possible_duplicate = db.query(
        models.PossibleDuplicate
    ).filter(
        models.PossibleDuplicate.id == possible_duplicate_id
    ).first()

    if not possible_duplicate:
        raise HTTPException(
            status_code=404,
            detail="Possible duplicate not found"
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
