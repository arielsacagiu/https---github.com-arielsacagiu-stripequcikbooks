"""
Endpoints for managing reconciliation exceptions.
"""
from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import or_

from .. import models, schemas
from ..auth import get_current_user
from ..db.database import get_db
from ..services.exceptions_service import ExceptionService

router = APIRouter(
    prefix="/exceptions",
    tags=["exceptions"],
    responses={404: {"description": "Not found"}},
)

def get_exception_service(db: Session = Depends(get_db)) -> ExceptionService:
    """Dependency for getting the exception service."""
    return ExceptionService(db)

@router.get("/", response_model=List[schemas.Exception])
async def list_exceptions(
    skip: int = 0,
    limit: int = 100,
    is_resolved: Optional[bool] = None,
    error_type: Optional[str] = None,
    severity: Optional[str] = None,
    current_user: models.User = Depends(get_current_user),
    exception_service: ExceptionService = Depends(get_exception_service)
):
    """
    List all exceptions with optional filtering.
    """
    result = exception_service.list_exceptions(
        org_id=current_user.org_id,
        is_resolved=is_resolved,
        exception_type=error_type,
        severity=severity,
        page=(skip // limit) + 1,
        page_size=limit
    )
    return result["data"]

@router.get("/stats", response_model=schemas.ExceptionStats)
async def get_exception_stats(
    days: int = 30,
    current_user: models.User = Depends(get_current_user),
    exception_service: ExceptionService = Depends(get_exception_service)
):
    """
    Get statistics about exceptions.
    """
    return exception_service.get_exception_stats(
        org_id=current_user.org_id,
        days=days
    )

@router.get("/{exception_id}", response_model=schemas.Exception)
async def get_exception(
    exception_id: int,
    current_user: models.User = Depends(get_current_user),
    exception_service: ExceptionService = Depends(get_exception_service)
):
    """
    Get a specific exception by ID.
    """
    exception = exception_service.get_exception(exception_id)
    if not exception or exception.org_id != current_user.org_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Exception not found"
        )
    return exception

@router.patch("/{exception_id}/resolve", response_model=schemas.Exception)
async def resolve_exception(
    exception_id: int,
    resolution: schemas.ExceptionResolution,
    current_user: models.User = Depends(get_current_user),
    exception_service: ExceptionService = Depends(get_exception_service)
):
    """
    Mark an exception as resolved.
    """
    # First verify the exception exists and belongs to the user's org
    exception = exception_service.get_exception(exception_id)
    if not exception or exception.org_id != current_user.org_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Exception not found"
        )
    
    # Resolve the exception
    return exception_service.resolve_exception(
        exception_id=exception_id,
        resolution_notes=resolution.notes,
        resolved_by=current_user.id
    )

@router.post("/log", response_model=schemas.Exception)
async def log_exception(
    exception: schemas.ExceptionCreate,
    current_user: models.User = Depends(get_current_user),
    exception_service: ExceptionService = Depends(get_exception_service)
):
    """
    Log a new reconciliation exception.
    """
    return exception_service.create_exception(
        org_id=current_user.org_id,
        exception_data=exception
    )

@router.get("/types", response_model=List[str])
async def get_exception_types(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get a list of all unique exception types.
    """
    types = db.query(models.SyncException.error_type)\
        .filter(models.SyncException.org_id == current_user.org_id)\
        .distinct()\
        .all()
    return [t[0] for t in types]
