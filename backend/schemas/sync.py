""
Pydantic models for sync-related endpoints.
"""
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field
from datetime import datetime
from enum import Enum

class SyncStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"

class SyncType(str, Enum):
    INITIAL = "initial"
    INCREMENTAL = "incremental"
    MANUAL = "manual"
    WEBHOOK = "webhook"

class SyncJobBase(BaseModel):
    job_type: SyncType
    status: SyncStatus = SyncStatus.PENDING
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    records_processed: int = 0
    records_created: int = 0
    records_updated: int = 0
    records_failed: int = 0
    error_message: Optional[str] = None

class SyncJobCreate(SyncJobBase):
    org_id: int

class SyncJobUpdate(SyncJobBase):
    status: Optional[SyncStatus] = None
    end_time: Optional[datetime] = None
    error_message: Optional[str] = None

class SyncJobInDB(SyncJobBase):
    id: int
    org_id: int
    created_at: datetime

    class Config:
        orm_mode = True

class SyncLogBase(BaseModel):
    log_level: str  # 'info', 'warning', 'error', 'debug'
    message: str
    details: Optional[Dict[str, Any]] = None

class SyncLogCreate(SyncLogBase):
    job_id: int

class SyncLogInDB(SyncLogBase):
    id: int
    job_id: int
    created_at: datetime

    class Config:
        orm_mode = True

class SyncSchedule(BaseModel):
    enabled: bool
    interval_hours: int
    next_run: Optional[datetime] = None

class SyncScheduleUpdate(BaseModel):
    enabled: Optional[bool] = None
    interval_hours: Optional[int] = Field(
        None, 
        ge=1, 
        le=168,  # Max 1 week
        description="Sync interval in hours (1-168, i.e., 1 hour to 1 week)"
    )

class SyncStats(BaseModel):
    total_jobs: int
    successful_jobs: int
    failed_jobs: int
    avg_duration_seconds: Optional[float] = None
    last_sync: Optional[datetime] = None
    next_scheduled: Optional[datetime] = None

class SyncStatusResponse(BaseModel):
    status: SyncStatus
    last_sync: Optional[datetime] = None
    next_sync: Optional[datetime] = None
    stats: Optional[SyncStats] = None
