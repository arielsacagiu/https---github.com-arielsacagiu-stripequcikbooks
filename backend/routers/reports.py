"""
Endpoints for generating reconciliation reports and dashboards.
"""
from fastapi import APIRouter, Depends, HTTPException
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any
from sqlalchemy.orm import Session
from sqlalchemy import func, and_

from ..db.database import get_db
from ..models import (
    SyncJob, SyncLog, StripeQBORecord, Organization, User
)
from ..services import reporting_service

router = APIRouter()

@router.get("/summary")
async def get_reconciliation_summary(
    start_date: str = None,
    end_date: str = None,
    org_id: int = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Get a summary of reconciled transactions for the given date range.
    
    Args:
        start_date: Start date in YYYY-MM-DD format (default: 30 days ago)
        end_date: End date in YYYY-MM-DD format (default: today)
        org_id: Organization ID (default: current user's org)
        
    Returns:
        Dict with reconciliation summary
    """
    # Set default date range if not provided
    if not end_date:
        end_date = datetime.utcnow()
    else:
        end_date = datetime.strptime(end_date, "%Y-%m-%d")
    
    if not start_date:
        start_date = end_date - timedelta(days=30)
    else:
        start_date = datetime.strptime(start_date, "%Y-%m-%d")
    
    # Use current user's org if not specified
    if not org_id and current_user:
        org_id = current_user.org_id
    
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization ID is required")
    
    # Get summary data
    summary = reporting_service.get_reconciliation_summary(
        db=db,
        org_id=org_id,
        start_date=start_date,
        end_date=end_date
    )
    
    return summary

@router.get("/transactions")
async def get_reconciled_transactions(
    start_date: str = None,
    end_date: str = None,
    status: str = None,
    page: int = 1,
    page_size: int = 50,
    org_id: int = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Get paginated list of reconciled transactions.
    
    Args:
        start_date: Start date in YYYY-MM-DD format
        end_date: End date in YYYY-MM-DD format
        status: Filter by status (e.g., 'matched', 'unmatched', 'error')
        page: Page number (1-based)
        page_size: Number of items per page
        org_id: Organization ID
        
    Returns:
        Paginated list of transactions with reconciliation status
    """
    # Set default date range if not provided
    if not end_date:
        end_date = datetime.utcnow()
    else:
        end_date = datetime.strptime(end_date, "%Y-%m-%d")
    
    if not start_date:
        start_date = end_date - timedelta(days=30)
    else:
        start_date = datetime.strptime(start_date, "%Y-%m-%d")
    
    # Use current user's org if not specified
    if not org_id and current_user:
        org_id = current_user.org_id
    
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization ID is required")
    
    # Build query
    query = db.query(StripeQBORecord).filter(
        StripeQBORecord.org_id == org_id,
        StripeQBORecord.created_at >= start_date,
        StripeQBORecord.created_at <= end_date
    )
    
    # Apply status filter if provided
    if status:
        query = query.filter(StripeQBORecord.status == status)
    
    # Get total count for pagination
    total = query.count()
    
    # Apply pagination
    offset = (page - 1) * page_size
    records = query.offset(offset).limit(page_size).all()
    
    # Format response
    transactions = [
        {
            "id": record.id,
            "stripe_id": record.stripe_id,
            "stripe_type": record.stripe_type,
            "qbo_id": record.qbo_id,
            "qbo_type": record.qbo_type,
            "amount": float(record.amount) if record.amount else None,
            "currency": record.currency,
            "status": record.status,
            "created_at": record.created_at.isoformat(),
            "processed_at": record.processed_at.isoformat() if record.processed_at else None,
            "error_message": record.error_message
        }
        for record in records
    ]
    
    return {
        "data": transactions,
        "pagination": {
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size
        }
    }

@router.get("/exceptions")
async def get_reconciliation_exceptions(
    start_date: str = None,
    end_date: str = None,
    severity: str = None,
    resolved: bool = False,
    page: int = 1,
    page_size: int = 50,
    org_id: int = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Get paginated list of reconciliation exceptions.
    
    Args:
        start_date: Start date in YYYY-MM-DD format
        end_date: End date in YYYY-MM-DD format
        severity: Filter by severity (e.g., 'warning', 'error')
        resolved: Filter by resolved status
        page: Page number (1-based)
        page_size: Number of items per page
        org_id: Organization ID
        
    Returns:
        Paginated list of reconciliation exceptions
    """
    # This would be implemented similarly to get_reconciled_transactions
    # but querying a ReconciliationException model
    # ...
    
    return {"message": "Not implemented yet"}

def get_current_user():
    # This would be implemented to get the current authenticated user
    # from the JWT token or session
    pass
