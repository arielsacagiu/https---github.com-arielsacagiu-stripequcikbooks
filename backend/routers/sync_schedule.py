"""
Endpoints for managing sync schedules.
"""
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from .. import models, schemas
from ..auth import get_current_user
from ..db.database import get_db
from ..services.scheduler import scheduler_service
from ..services.audit_service import AuditService

router = APIRouter(
    prefix="/sync/schedule",
    tags=["sync"],
    responses={404: {"description": "Not found"}},
)

def get_audit_service(db: Session = Depends(get_db)) -> AuditService:
    """Dependency for getting the audit service."""
    return AuditService(db)

@router.get("", response_model=schemas.SyncSchedule)
async def get_sync_schedule(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get the current sync schedule for the organization.
    """
    org = db.query(models.Organization).get(current_user.org_id)
    if not org:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found"
        )
    
    schedule = scheduler_service.get_sync_schedule(current_user.org_id)
    if not schedule:
        # Return default schedule if no job is scheduled
        return {
            "enabled": False,
            "interval_hours": org.sync_interval or 24,
            "next_run": None
        }
    
    return schedule

@router.post("", response_model=schemas.SyncSchedule)
async def set_sync_schedule(
    schedule: schemas.SyncScheduleUpdate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
    audit_service: AuditService = Depends(get_audit_service)
):
    """
    Update the sync schedule for the organization.
    """
    org = db.query(models.Organization).get(current_user.org_id)
    if not org:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found"
        )
    
    # Update the organization's sync interval
    if schedule.interval_hours is not None:
        org.sync_interval = schedule.interval_hours
        db.commit()
    
    # Handle enable/disable
    if schedule.enabled is not None:
        if schedule.enabled:
            # Import here to avoid circular imports
            from ..sync import run_sync
            
            # Schedule the job
            scheduler_service.schedule_sync_job(
                org_id=current_user.org_id,
                sync_func=run_sync,
                interval_hours=schedule.interval_hours or org.sync_interval or 24,
                args=[current_user.id]  # Pass user ID for audit logging
            )
            
            # Log the action
            await audit_service.log_action(
                action="sync_schedule_updated",
                user_id=current_user.id,
                org_id=current_user.org_id,
                entity_type="Organization",
                entity_id=current_user.org_id,
                details={
                    "enabled": True,
                    "interval_hours": schedule.interval_hours or org.sync_interval or 24
                }
            )
        else:
            # Disable the job
            scheduler_service.remove_sync_job(current_user.org_id)
            
            # Log the action
            await audit_service.log_action(
                action="sync_schedule_disabled",
                user_id=current_user.id,
                org_id=current_user.org_id,
                entity_type="Organization",
                entity_id=current_user.org_id
            )
    
    # Return the updated schedule
    updated_schedule = scheduler_service.get_sync_schedule(current_user.org_id)
    if not updated_schedule:
        return {
            "enabled": False,
            "interval_hours": org.sync_interval or 24,
            "next_run": None
        }
    
    return updated_schedule

@router.post("/run-now", status_code=status.HTTP_202_ACCEPTED)
async def trigger_sync_now(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
    audit_service: AuditService = Depends(get_audit_service)
):
    """
    Trigger an immediate sync for the organization.
    """
    org = db.query(models.Organization).get(current_user.org_id)
    if not org:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found"
        )
    
    # Import here to avoid circular imports
    from ..sync import run_sync
    
    # Trigger the job immediately
    success = scheduler_service.run_job_now(current_user.org_id)
    
    if not success:
        # If no scheduled job exists, run it directly
        await run_sync(current_user.org_id, current_user.id)
    
    # Log the action
    await audit_service.log_action(
        action="manual_sync_triggered",
        user_id=current_user.id,
        org_id=current_user.org_id,
        entity_type="Organization",
        entity_id=current_user.org_id
    )
    
    return {"detail": "Sync started successfully"}
