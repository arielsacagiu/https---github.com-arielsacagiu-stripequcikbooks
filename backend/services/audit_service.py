"""
Service for logging and retrieving audit trail information.
"""
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session
from sqlalchemy import desc, and_

from .. import models
from ..schemas import AuditLogCreate

class AuditService:
    """Service for managing audit logs."""
    
    def __init__(self, db: Session):
        """Initialize the service with a database session."""
        self.db = db
    
    def log_action(
        self,
        action: str,
        user_id: Optional[int],
        org_id: int,
        entity_type: str = None,
        entity_id: str = None,
        details: Dict[str, Any] = None,
        request: Any = None
    ) -> models.AuditLog:
        """
        Log an action to the audit trail.
        
        Args:
            action: The action being logged (e.g., 'user_login', 'stripe_connected')
            user_id: ID of the user performing the action (None for system actions)
            org_id: Organization ID
            entity_type: Type of entity being acted upon (e.g., 'User', 'StripeAccount')
            entity_id: ID of the entity being acted upon
            details: Additional context about the action
            request: Optional FastAPI Request object to extract IP and user agent
            
        Returns:
            The created AuditLog record
        """
        ip_address = None
        user_agent = None
        
        if request:
            # Get client IP address
            if "x-forwarded-for" in request.headers:
                ip_address = request.headers["x-forwarded-for"].split(",")[0]
            elif "x-real-ip" in request.headers:
                ip_address = request.headers["x-real-ip"]
            else:
                ip_address = request.client.host if request.client else None
            
            # Get user agent
            user_agent = request.headers.get("user-agent")
        
        # Create the audit log entry
        log = models.AuditLog(
            user_id=user_id,
            org_id=org_id,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id else None,
            ip_address=ip_address,
            user_agent=user_agent,
            details=details or {}
        )
        
        self.db.add(log)
        self.db.commit()
        self.db.refresh(log)
        
        return log
    
    def get_logs(
        self,
        org_id: int,
        action: str = None,
        entity_type: str = None,
        entity_id: str = None,
        user_id: int = None,
        start_date: datetime = None,
        end_date: datetime = None,
        page: int = 1,
        page_size: int = 50
    ) -> Dict[str, Any]:
        """
        Retrieve audit logs with filtering and pagination.
        
        Args:
            org_id: Organization ID
            action: Filter by action type
            entity_type: Filter by entity type
            entity_id: Filter by entity ID
            user_id: Filter by user ID
            start_date: Filter logs after this date
            end_date: Filter logs before this date
            page: Page number (1-based)
            page_size: Number of items per page
            
        Returns:
            Dict containing logs and pagination info
        """
        query = self.db.query(models.AuditLog).filter(
            models.AuditLog.org_id == org_id
        )
        
        # Apply filters
        if action:
            query = query.filter(models.AuditLog.action == action)
        if entity_type:
            query = query.filter(models.AuditLog.entity_type == entity_type)
        if entity_id:
            query = query.filter(models.AuditLog.entity_id == str(entity_id))
        if user_id is not None:
            query = query.filter(models.AuditLog.user_id == user_id)
        if start_date:
            query = query.filter(models.AuditLog.created_at >= start_date)
        if end_date:
            # Add 1 day to end_date to include the entire day
            query = query.filter(models.AuditLog.created_at < end_date + timedelta(days=1))
        
        # Get total count for pagination
        total = query.count()
        
        # Apply pagination and ordering
        offset = (page - 1) * page_size
        logs = query.order_by(desc(models.AuditLog.created_at))\
                   .offset(offset)\
                   .limit(page_size)\
                   .all()
        
        return {
            'data': logs,
            'pagination': {
                'total': total,
                'page': page,
                'page_size': page_size,
                'total_pages': (total + page_size - 1) // page_size
            }
        }
    
    def get_activity_summary(
        self,
        org_id: int,
        days: int = 30
    ) -> Dict[str, Any]:
        """
        Get a summary of recent activity.
        
        Args:
            org_id: Organization ID
            days: Number of days to include in the summary
            
        Returns:
            Dict with activity summary
        """
        cutoff_date = datetime.utcnow() - timedelta(days=days)
        
        # Get total actions
        total_actions = self.db.query(models.AuditLog).filter(
            models.AuditLog.org_id == org_id,
            models.AuditLog.created_at >= cutoff_date
        ).count()
        
        # Get actions by type
        actions_by_type = self.db.query(
            models.AuditLog.action,
            models.AuditLog.entity_type,
            func.count(models.AuditLog.id).label('count')
        ).filter(
            models.AuditLog.org_id == org_id,
            models.AuditLog.created_at >= cutoff_date
        ).group_by(
            models.AuditLog.action,
            models.AuditLog.entity_type
        ).all()
        
        # Get actions by user
        actions_by_user = self.db.query(
            models.User.email,
            func.count(models.AuditLog.id).label('count')
        ).join(
            models.AuditLog,
            models.AuditLog.user_id == models.User.id
        ).filter(
            models.AuditLog.org_id == org_id,
            models.AuditLog.created_at >= cutoff_date
        ).group_by(
            models.User.email
        ).order_by(
            func.count(models.AuditLog.id).desc()
        ).limit(10).all()
        
        # Get daily activity
        daily_activity = self.db.query(
            func.date(models.AuditLog.created_at).label('date'),
            func.count(models.AuditLog.id).label('count')
        ).filter(
            models.AuditLog.org_id == org_id,
            models.AuditLog.created_at >= cutoff_date
        ).group_by(
            func.date(models.AuditLog.created_at)
        ).order_by(
            func.date(models.AuditLog.created_at).desc()
        ).all()
        
        return {
            'total_actions': total_actions,
            'actions_by_type': [
                {'action': f"{a[0]}:{a[1]}", 'count': a[2]}
                for a in actions_by_type
            ],
            'top_users': [
                {'email': u[0], 'count': u[1]}
                for u in actions_by_user
            ],
            'daily_activity': [
                {'date': d[0].isoformat(), 'count': d[1]}
                for d in daily_activity
            ]
        }
