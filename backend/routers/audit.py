"""
Endpoints for accessing audit logs.
"""
from datetime import datetime, timedelta
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from .. import models, schemas
from ..auth import get_current_user
from ..db.database import get_db
from ..services.audit_service import AuditService

router = APIRouter(
    prefix="/audit",
    tags=["audit"],
    dependencies=[Depends(get_current_user)],  # Require authentication for all endpoints
    responses={403: {"description": "Forbidden - Requires admin access"}},
)

def get_audit_service(db: Session = Depends(get_db)) -> AuditService:
    """Dependency for getting the audit service."""
    return AuditService(db)

@router.get("/logs", response_model=schemas.AuditLogList)
async def get_audit_logs(
    action: Optional[str] = None,
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
    user_id: Optional[int] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    page: int = 1,
    page_size: int = 50,
    current_user: models.User = Depends(get_current_user),
    audit_service: AuditService = Depends(get_audit_service)
):
    """
    Retrieve audit logs with filtering and pagination.
    
    Only administrators can view audit logs for all users within their organization.
    Regular users can only view their own audit logs.
    """
    # Non-admin users can only see their own logs
    if not current_user.is_admin:
        if user_id and user_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only administrators can view other users' audit logs"
            )
        user_id = current_user.id
    
    # Default to last 30 days if no date range is specified
    if not start_date and not end_date:
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=30)
    
    return audit_service.get_logs(
        org_id=current_user.org_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        user_id=user_id,
        start_date=start_date,
        end_date=end_date,
        page=page,
        page_size=page_size
    )

@router.get("/summary", response_model=schemas.AuditSummary)
async def get_audit_summary(
    days: int = 30,
    current_user: models.User = Depends(get_current_user),
    audit_service: AuditService = Depends(get_audit_service)
):
    """
    Get a summary of recent audit activity.
    
    Only administrators can access this endpoint.
    """
    if not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can view audit summaries"
        )
    
    return audit_service.get_activity_summary(
        org_id=current_user.org_id,
        days=days
    )

@router.get("/actions", response_model=List[str])
async def get_audit_actions(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get a list of all unique audit actions.
    """
    actions = db.query(models.AuditLog.action)\
        .filter(models.AuditLog.org_id == current_user.org_id)\
        .distinct()\
        .all()
    return [a[0] for a in actions]

@router.get("/entity-types", response_model=List[str])
async def get_audit_entity_types(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get a list of all unique entity types in the audit log.
    """
    entity_types = db.query(models.AuditLog.entity_type)\
        .filter(
            models.AuditLog.org_id == current_user.org_id,
            models.AuditLog.entity_type.isnot(None)
        )\
        .distinct()\
        .all()
    return [et[0] for et in entity_types if et[0]]
