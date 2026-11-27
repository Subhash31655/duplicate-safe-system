"""Idempotent additive schema setup and legacy admin bootstrap for duplicate_safe_db_test."""

import os
import secrets
from pathlib import Path
from sqlalchemy import text
from database import BASE_DIR, engine, SessionLocal, Base
import models
from auth import hash_password


def ensure_auth_secret():
    """Ensure AUTH_SECRET exists in backend/.env without overwriting DATABASE_URL or printing secrets."""
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        raise RuntimeError("backend/.env not found")

    content = env_path.read_text(encoding="utf-8")
    has_secret = any(
        line.strip().startswith("AUTH_SECRET=") and len(line.split("=", 1)[1].strip()) >= 32
        for line in content.splitlines()
        if not line.strip().startswith("#")
    )
    if not has_secret:
        secret = secrets.token_hex(32)
        suffix = "" if content.endswith("\n") or not content else "\n"
        env_path.write_text(f"{content}{suffix}AUTH_SECRET={secret}\n", encoding="utf-8")


def verify_test_database():
    """Refuse to run against the original duplicate_safe_db database."""
    with engine.connect() as conn:
        db_name = conn.execute(text("SELECT current_database()")).scalar()
    if db_name != "duplicate_safe_db_test":
        raise RuntimeError(
            f"Refusing to run auth setup against '{db_name}'. Expected 'duplicate_safe_db_test'."
        )
    return db_name


def apply_additive_schema():
    """Create new auth tables and add nullable user_id ownership columns with indexes."""
    Base.metadata.create_all(bind=engine)

    ddl_statements = [
        "ALTER TABLE datasets ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users(id)",
        "CREATE INDEX IF NOT EXISTS ix_datasets_user_id ON datasets (user_id)",
        "ALTER TABLE processing_jobs ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users(id)",
        "CREATE INDEX IF NOT EXISTS ix_processing_jobs_user_id ON processing_jobs (user_id)",
        "CREATE INDEX IF NOT EXISTS ix_processing_jobs_dataset_id ON processing_jobs (dataset_id)",
        "CREATE INDEX IF NOT EXISTS ix_duplicate_groups_dataset_id ON duplicate_groups (dataset_id)",
        "CREATE INDEX IF NOT EXISTS ix_duplicate_groups_job_id ON duplicate_groups (job_id)",
        "CREATE INDEX IF NOT EXISTS ix_merge_diagnostics_duplicate_group_id ON merge_diagnostics (duplicate_group_id)",
        "CREATE INDEX IF NOT EXISTS ix_merge_results_dataset_id ON merge_results (dataset_id)",
        "CREATE INDEX IF NOT EXISTS ix_merge_results_job_id ON merge_results (job_id)",
        "CREATE INDEX IF NOT EXISTS ix_possible_duplicates_dataset_id ON possible_duplicates (dataset_id)",
        "CREATE INDEX IF NOT EXISTS ix_possible_duplicates_job_id ON possible_duplicates (job_id)",
    ]
    with engine.begin() as conn:
        for stmt in ddl_statements:
            conn.execute(text(stmt))


def bootstrap_legacy_admin():
    """Create legacy/demo admin if absent and assign any unowned existing datasets/jobs."""
    admin_email = "admin@duplicatesafe.local"
    admin_name = "Legacy Administrator"
    creds_path = BASE_DIR / ".admin-bootstrap.local"

    db = SessionLocal()
    try:
        admin = (
            db.query(models.User)
            .filter(models.User.email_normalized == admin_email)
            .first()
        )
        created_admin = False

        if not admin:
            temp_password = secrets.token_urlsafe(16)
            admin = models.User(
                full_name=admin_name,
                email=admin_email,
                email_normalized=admin_email,
                password_hash=hash_password(temp_password),
                role="admin",
                is_active=True,
                must_change_password=True,
            )
            db.add(admin)
            db.flush()
            created_admin = True
            creds_path.write_text(
                f"LEGACY_ADMIN_EMAIL={admin_email}\n"
                f"LEGACY_ADMIN_TEMP_PASSWORD={temp_password}\n",
                encoding="utf-8",
            )

        updated_datasets = (
            db.query(models.Dataset)
            .filter(models.Dataset.user_id.is_(None))
            .update({models.Dataset.user_id: admin.id}, synchronize_session=False)
        )

        # Backfill processing_jobs.user_id from owning dataset
        unowned_jobs = (
            db.query(models.ProcessingJob)
            .filter(models.ProcessingJob.user_id.is_(None))
            .all()
        )
        updated_jobs = 0
        if unowned_jobs:
            dataset_owners = {
                ds.id: ds.user_id
                for ds in db.query(models.Dataset).all()
            }
            for job in unowned_jobs:
                owner_id = dataset_owners.get(job.dataset_id, admin.id)
                job.user_id = owner_id
                updated_jobs += 1

        db.commit()
        return {
            "admin_id": admin.id,
            "admin_email": admin.email,
            "created_admin": created_admin,
            "must_change_password": admin.must_change_password,
            "assigned_datasets": updated_datasets,
            "assigned_jobs": updated_jobs,
            "credentials_file": str(creds_path) if created_admin else None,
        }
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    ensure_auth_secret()
    db_name = verify_test_database()
    apply_additive_schema()
    summary = bootstrap_legacy_admin()
    print(f"Database verified: {db_name}")
    print(
        f"Legacy admin ready (id={summary['admin_id']}, email={summary['admin_email']}, "
        f"created={summary['created_admin']}, must_change_password={summary['must_change_password']})"
    )
    print(
        f"Assigned datasets={summary['assigned_datasets']}, jobs={summary['assigned_jobs']}"
    )
    if summary["credentials_file"]:
        print("Temporary credentials saved locally to backend/.admin-bootstrap.local (gitignored).")
