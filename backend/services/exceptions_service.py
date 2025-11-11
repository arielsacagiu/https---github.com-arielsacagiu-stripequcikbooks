"""
Service for handling reconciliation exceptions and issues.
"""
from datetime import datetime
from typing import Dict, List, Optional, Any
from sqlalchemy.orm import Session
from sqlalchemy import func, and_

from ..models import ReconciliationException, StripeQBORecord, db
from ..schemas import ExceptionCreate, ExceptionUpdate

class ExceptionService:
    """Service for managing reconciliation exceptions."""
    
    def __init__(self, db_session: Session):
        """Initialize the service with a database session."""
        self.db = db_session
    
    def create_exception(
        self,
        org_id: int,
        exception_data: ExceptionCreate
    ) -> ReconciliationException:
        """
        Create a new reconciliation exception.
        
        Args:
            org_id: Organization ID
            exception_data: Exception data
            
        Returns:
            The created exception
        """
        exception = ReconciliationException(
            org_id=org_id,
            **exception_data.dict()
        )
        
        self.db.add(exception)
        self.db.commit()
        self.db.refresh(exception)
        
        return exception
    
    def get_exception(self, exception_id: int) -> Optional[ReconciliationException]:
        """
        Get an exception by ID.
        
        Args:
            exception_id: Exception ID
            
        Returns:
            The exception, or None if not found
        """
        return self.db.query(ReconciliationException).get(exception_id)
    
    def update_exception(
        self,
        exception_id: int,
        updates: ExceptionUpdate
    ) -> Optional[ReconciliationException]:
        """
        Update an existing exception.
        
        Args:
            exception_id: Exception ID
            updates: Fields to update
            
        Returns:
            The updated exception, or None if not found
        """
        exception = self.db.query(ReconciliationException).get(exception_id)
        if not exception:
            return None
            
        update_data = updates.dict(exclude_unset=True)
        for field, value in update_data.items():
            setattr(exception, field, value)
            
        exception.updated_at = datetime.utcnow()
        
        self.db.commit()
        self.db.refresh(exception)
        
        return exception
    
    def resolve_exception(
        self,
        exception_id: int,
        resolution_notes: str = None
    ) -> Optional[ReconciliationException]:
        """
        Mark an exception as resolved.
        
        Args:
            exception_id: Exception ID
            resolution_notes: Optional notes about the resolution
            
        Returns:
            The resolved exception, or None if not found
        """
        exception = self.db.query(ReconciliationException).get(exception_id)
        if not exception:
            return None
            
        exception.is_resolved = True
        exception.resolved_at = datetime.utcnow()
        exception.resolution_notes = resolution_notes or exception.resolution_notes
        
        self.db.commit()
        self.db.refresh(exception)
        
        return exception
    
    def list_exceptions(
        self,
        org_id: int,
        is_resolved: bool = None,
        exception_type: str = None,
        severity: str = None,
        page: int = 1,
        page_size: int = 50
    ) -> Dict[str, Any]:
        """
        List exceptions with filtering and pagination.
        
        Args:
            org_id: Organization ID
            is_resolved: Filter by resolved status
            exception_type: Filter by exception type
            severity: Filter by severity
            page: Page number (1-based)
            page_size: Number of items per page
            
        Returns:
            Dict with paginated results and metadata
        """
        query = self.db.query(ReconciliationException).filter(
            ReconciliationException.org_id == org_id
        )
        
        # Apply filters
        if is_resolved is not None:
            query = query.filter(ReconciliationException.is_resolved == is_resolved)
            
        if exception_type:
            query = query.filter(ReconciliationException.exception_type == exception_type)
            
        if severity:
            query = query.filter(ReconciliationException.severity == severity)
        
        # Get total count for pagination
        total = query.count()
        
        # Apply pagination
        offset = (page - 1) * page_size
        exceptions = query.order_by(
            ReconciliationException.created_at.desc()
        ).offset(offset).limit(page_size).all()
        
        return {
            'data': exceptions,
            'pagination': {
                'total': total,
                'page': page,
                'page_size': page_size,
                'total_pages': (total + page_size - 1) // page_size
            }
        }
    
    def log_stripe_qbo_mismatch(
        self,
        org_id: int,
        stripe_id: str,
        qbo_id: str = None,
        error_message: str = None,
        severity: str = 'warning',
        metadata: Dict[str, Any] = None
    ) -> ReconciliationException:
        """
        Log a mismatch between Stripe and QBO records.
        
        Args:
            org_id: Organization ID
            stripe_id: Stripe transaction ID
            qbo_id: QBO transaction ID (if any)
            error_message: Error message
            severity: Severity level (info, warning, error)
            metadata: Additional metadata
            
        Returns:
            The created exception
        """
        exception_data = ExceptionCreate(
            exception_type='stripe_qbo_mismatch',
            severity=severity,
            description=error_message or 'Mismatch between Stripe and QBO records',
            metadata={
                'stripe_id': stripe_id,
                'qbo_id': qbo_id,
                **(metadata or {})
            },
            suggested_action='Review and reconcile the records manually',
            is_resolved=False
        )
        
        return self.create_exception(org_id, exception_data)
    
    def log_sync_error(
        self,
        org_id: int,
        job_id: int = None,
        error_message: str = None,
        severity: str = 'error',
        metadata: Dict[str, Any] = None
    ) -> ReconciliationException:
        """
        Log a sync error.
        
        Args:
            org_id: Organization ID
            job_id: Sync job ID (if any)
            error_message: Error message
            severity: Severity level (info, warning, error)
            metadata: Additional metadata
            
        Returns:
            The created exception
        """
        exception_data = ExceptionCreate(
            exception_type='sync_error',
            severity=severity,
            description=error_message or 'Error during sync operation',
            metadata={
                'job_id': job_id,
                **(metadata or {})
            },
            suggested_action='Review the error and retry the operation',
            is_resolved=False
        )
        
        return self.create_exception(org_id, exception_data)
    
    def log_validation_error(
        self,
        org_id: int,
        error_message: str,
        severity: str = 'warning',
        metadata: Dict[str, Any] = None
    ) -> ReconciliationException:
        """
        Log a data validation error.
        
        Args:
            org_id: Organization ID
            error_message: Error message
            severity: Severity level (info, warning, error)
            metadata: Additional metadata
            
        Returns:
            The created exception
        """
        exception_data = ExceptionCreate(
            exception_type='validation_error',
            severity=severity,
            description=error_message,
            metadata=metadata or {},
            suggested_action='Review and correct the data',
            is_resolved=False
        )
        
        return self.create_exception(org_id, exception_data)
    
    def get_exception_stats(
        self,
        org_id: int,
        days: int = 30
    ) -> Dict[str, Any]:
        """
        Get statistics about exceptions.
        
        Args:
            org_id: Organization ID
            days: Number of days to include in the stats
            
        Returns:
            Dict with exception statistics
        """
        cutoff_date = datetime.utcnow() - timedelta(days=days)
        
        # Total exceptions
        total = self.db.query(ReconciliationException).filter(
            ReconciliationException.org_id == org_id,
            ReconciliationException.created_at >= cutoff_date
        ).count()
        
        # Exceptions by type
        by_type = self.db.query(
            ReconciliationException.exception_type,
            func.count(ReconciliationException.id).label('count')
        ).filter(
            ReconciliationException.org_id == org_id,
            ReconciliationException.created_at >= cutoff_date
        ).group_by(
            ReconciliationException.exception_type
        ).all()
        
        # Exceptions by severity
        by_severity = self.db.query(
            ReconciliationException.severity,
            func.count(ReconciliationException.id).label('count')
        ).filter(
            ReconciliationException.org_id == org_id,
            ReconciliationException.created_at >= cutoff_date
        ).group_by(
            ReconciliationException.severity
        ).all()
        
        # Unresolved exceptions
        unresolved = self.db.query(ReconciliationException).filter(
            ReconciliationException.org_id == org_id,
            ReconciliationException.is_resolved == False
        ).count()
        
        return {
            'total': total,
            'unresolved': unresolved,
            'by_type': dict(by_type),
            'by_severity': dict(by_severity)
        }
