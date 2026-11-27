from sqlalchemy import (
    Integer,
    String,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    JSON,
    Index,
    UniqueConstraint,
    func,
    ForeignKey
)
from sqlalchemy.orm import Mapped, mapped_column
from database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True
    )

    full_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False
    )

    email: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )

    email_normalized: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        index=True,
        nullable=False
    )

    password_hash: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )

    role: Mapped[str] = mapped_column(
        String(50),
        default="user",
        nullable=False
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False
    )

    must_change_password: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False
    )

    created_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )


class UserSession(Base):
    __tablename__ = "user_sessions"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True
    )

    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id"),
        index=True,
        nullable=False
    )

    token_hash: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        index=True,
        nullable=False
    )

    csrf_token: Mapped[str] = mapped_column(
        String(64),
        nullable=False
    )

    expires_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True),
        nullable=False
    )

    revoked_at: Mapped[DateTime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    created_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )


class Dataset(Base):
    __tablename__ = "datasets"

    # Unique ID for each dataset
    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True
    )

    user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id"),
        index=True,
        nullable=True
    )

    # Dataset details
    dataset_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )

    file_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )
    
    stored_file_name: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True
    )


    file_size: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False
    )

    # Number of records in the CSV file
    row_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True
    )

    sha256_hash: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True
    )

    column_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True
    )

    columns_json: Mapped[list | None] = mapped_column(
        JSON,
        nullable=True
    )

    delimiter: Mapped[str | None] = mapped_column(
        String(8),
        nullable=True
    )

    encoding: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True
    )

    # Current dataset status
    status: Mapped[str] = mapped_column(
        String(50),
        default="uploaded",
        nullable=False
    )

    # Dataset upload date and time
    created_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )


class DatasetRecord(Base):
    __tablename__ = "dataset_records"
    __table_args__ = (
        UniqueConstraint(
            "dataset_id",
            "source_row_id",
            name="ux_dataset_records_dataset_row"
        ),
        Index("ix_dataset_records_dataset_id", "dataset_id"),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True
    )

    dataset_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("datasets.id"),
        nullable=False
    )

    source_row_id: Mapped[int] = mapped_column(
        Integer,
        nullable=False
    )

    raw_data: Mapped[dict] = mapped_column(
        JSON,
        nullable=False
    )

    normalized_data: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True
    )

    is_excluded: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False
    )

    exclusion_reason: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True
    )

    created_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

class ProcessingJob(Base):
    __tablename__ = "processing_jobs"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True
    )

    dataset_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("datasets.id"),
        nullable=False
    )

    user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id"),
        index=True,
        nullable=True
    )

    job_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False
    )

    status: Mapped[str] = mapped_column(
        String(50),
        default="pending",
        nullable=False
    )

    total_records: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False
    )

    processed_records: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False
    )

    created_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

class DuplicateGroup(Base):
    __tablename__ = "duplicate_groups"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True
    )

    dataset_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("datasets.id"),
        nullable=False
    )

    job_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("processing_jobs.id"),
        nullable=False
    )

    group_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False
    )
    
    row_indices: Mapped[list | None] = mapped_column(
        JSON,
        nullable=True
    )

    source_possible_duplicate_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("possible_duplicates.id"),
        nullable=True
    )


    duplicate_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False
    )

    similarity_score: Mapped[float] = mapped_column(
        Float,
        nullable=False
    )

    status: Mapped[str] = mapped_column(
        String(50),
        default="detected",
        nullable=False
    )

    created_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

class MergeDiagnostic(Base):
    __tablename__ = "merge_diagnostics"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True
    )

    duplicate_group_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("duplicate_groups.id"),
        nullable=False
    )

    field_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )

    conflicting_values: Mapped[str] = mapped_column(
        String(2000),
        nullable=False
    )

    recommended_value: Mapped[str | None] = mapped_column(
        String(1000),
        nullable=True
    )

    repair_action: Mapped[str] = mapped_column(
        String(100),
        default="review_required",
        nullable=False
    )

    status: Mapped[str] = mapped_column(
        String(50),
        default="pending",
        nullable=False
    )

    created_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

class MergeResult(Base):
    __tablename__ = "merge_results"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True
    )

    dataset_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("datasets.id"),
        nullable=False
    )

    job_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("processing_jobs.id"),
        nullable=False
    )

    total_records: Mapped[int] = mapped_column(
        Integer,
        nullable=False
    )

    merged_records: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False
    )

    duplicates_removed: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False
    )

    status: Mapped[str] = mapped_column(
        String(50),
        default="pending",
        nullable=False
    )

    completed_at: Mapped[DateTime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    created_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

class PossibleDuplicate(Base):
    __tablename__ = "possible_duplicates"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True
    )

    dataset_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("datasets.id"),
        nullable=False
    )

    job_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("processing_jobs.id"),
        nullable=False
    )

    group_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False
    )

    record_indices: Mapped[list] = mapped_column(
        JSON,
        nullable=False
    )

    record1_data: Mapped[dict] = mapped_column(
        JSON,
        nullable=False
    )

    record2_data: Mapped[dict] = mapped_column(
        JSON,
        nullable=False
    )

    similarity_score: Mapped[float] = mapped_column(
        Float,
        nullable=False
    )

    reason: Mapped[str] = mapped_column(
        String(500),
        nullable=False
    )

    status: Mapped[str] = mapped_column(
        String(50),
        default="pending",
        nullable=False
    )

    reviewed_at: Mapped[DateTime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    created_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )
