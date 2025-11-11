"""
Service for generating reconciliation reports and analytics.
"""
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
from decimal import Decimal
from sqlalchemy.orm import Session
from sqlalchemy import func, and_, or_

from ..models import (
    StripeQBORecord, SyncJob, SyncLog, Organization
)

def get_reconciliation_summary(
    db: Session,
    org_id: int,
    start_date: datetime,
    end_date: datetime
) -> Dict[str, Any]:
    """
    Generate a summary of reconciled transactions for the given date range.
    
    Args:
        db: Database session
        org_id: Organization ID
        start_date: Start of date range
        end_date: End of date range
        
    Returns:
        Dict with reconciliation summary
    """
    # Get total counts by status
    status_counts = db.query(
        StripeQBORecord.status,
        func.count(StripeQBORecord.id).label('count'),
        func.coalesce(func.sum(StripeQBORecord.amount), Decimal('0')).label('total_amount')
    ).filter(
        StripeQBORecord.org_id == org_id,
        StripeQBORecord.created_at >= start_date,
        StripeQBORecord.created_at <= end_date
    ).group_by(StripeQBORecord.status).all()
    
    # Get total fees and net amounts
    fee_info = db.query(
        func.sum(StripeQBORecord.fee_amount).label('total_fees'),
        func.sum(StripeQBORecord.net_amount).label('total_net')
    ).filter(
        StripeQBORecord.org_id == org_id,
        StripeQBORecord.status.in_(['processed', 'matched']),
        StripeQBORecord.created_at >= start_date,
        StripeQBORecord.created_at <= end_date
    ).first()
    
    # Get sync job stats
    sync_stats = db.query(
        func.count(SyncJob.id).label('total_jobs'),
        func.sum(SyncJob.duration_seconds).label('total_duration'),
        func.avg(SyncJob.duration_seconds).label('avg_duration')
    ).filter(
        SyncJob.org_id == org_id,
        SyncJob.start_time >= start_date,
        SyncJob.start_time <= end_date,
        SyncJob.status == 'completed'
    ).first()
    
    # Format response
    summary = {
        'date_range': {
            'start_date': start_date.isoformat(),
            'end_date': end_date.isoformat()
        },
        'transactions': {
            'total': 0,
            'by_status': {},
            'total_amount': 0.0,
            'total_fees': float(fee_info.total_fees) if fee_info and fee_info.total_fees else 0.0,
            'total_net': float(fee_info.total_net) if fee_info and fee_info.total_net else 0.0
        },
        'sync_stats': {
            'total_jobs': sync_stats.total_jobs if sync_stats and sync_stats.total_jobs else 0,
            'total_duration': sync_stats.total_duration if sync_stats and sync_stats.total_duration else 0,
            'avg_duration': round(sync_stats.avg_duration, 2) if sync_stats and sync_stats.avg_duration else 0
        },
        'currency': 'USD'  # Default, should be configurable per organization
    }
    
    # Add status counts
    for status, count, amount in status_counts:
        summary['transactions']['by_status'][status] = {
            'count': count,
            'amount': float(amount) if amount else 0.0
        }
        summary['transactions']['total'] += count
        summary['transactions']['total_amount'] += float(amount) if amount else 0.0
    
    return summary

def get_daily_reconciliation_metrics(
    db: Session,
    org_id: int,
    start_date: datetime,
    end_date: datetime
) -> List[Dict[str, Any]]:
    """
    Get daily reconciliation metrics for the given date range.
    
    Args:
        db: Database session
        org_id: Organization ID
        start_date: Start of date range
        end_date: End of date range
        
    Returns:
        List of daily metrics
    """
    # Generate date series for the range
    date_series = []
    current_date = start_date.date()
    end_date_dt = end_date.date()
    
    while current_date <= end_date_dt:
        date_series.append(current_date)
        current_date += timedelta(days=1)
    
    # Get daily transaction counts and amounts
    daily_totals = db.query(
        func.date(StripeQBORecord.created_at).label('date'),
        func.count(StripeQBORecord.id).label('count'),
        func.sum(StripeQBORecord.amount).label('amount')
    ).filter(
        StripeQBORecord.org_id == org_id,
        StripeQBORecord.created_at >= start_date,
        StripeQBORecord.created_at <= end_date
    ).group_by(
        func.date(StripeQBORecord.created_at)
    ).all()
    
    # Convert to dict for easier lookup
    daily_totals_dict = {
        row.date: {'count': row.count, 'amount': float(row.amount) if row.amount else 0.0}
        for row in daily_totals
    }
    
    # Format response
    metrics = []
    for date in date_series:
        date_str = date.isoformat()
        totals = daily_totals_dict.get(date, {'count': 0, 'amount': 0.0})
        
        metrics.append({
            'date': date_str,
            'transaction_count': totals['count'],
            'transaction_amount': totals['amount']
        })
    
    return metrics

def get_reconciliation_discrepancies(
    db: Session,
    org_id: int,
    start_date: datetime,
    end_date: datetime
) -> Dict[str, Any]:
    """
    Identify potential reconciliation discrepancies.
    
    Args:
        db: Database session
        org_id: Organization ID
        start_date: Start of date range
        end_date: End of date range
        
    Returns:
        Dict with discrepancy information
    """
    # Find transactions with potential issues
    issues = {
        'unmatched_transactions': [],
        'failed_syncs': [],
        'negative_balances': []
    }
    
    # Find unmatched transactions
    unmatched = db.query(StripeQBORecord).filter(
        StripeQBORecord.org_id == org_id,
        StripeQBORecord.status == 'unmatched',
        StripeQBORecord.created_at >= start_date,
        StripeQBORecord.created_at <= end_date
    ).order_by(StripeQBORecord.created_at.desc()).limit(10).all()
    
    for record in unmatched:
        issues['unmatched_transactions'].append({
            'id': record.id,
            'stripe_id': record.stripe_id,
            'stripe_type': record.stripe_type,
            'amount': float(record.amount) if record.amount else 0.0,
            'currency': record.currency,
            'created_at': record.created_at.isoformat(),
            'error_message': record.error_message
        })
    
    # Find failed sync jobs
    failed_jobs = db.query(SyncJob).filter(
        SyncJob.org_id == org_id,
        SyncJob.status == 'failed',
        SyncJob.start_time >= start_date,
        SyncJob.start_time <= end_date
    ).order_by(SyncJob.start_time.desc()).limit(5).all()
    
    for job in failed_jobs:
        issues['failed_syncs'].append({
            'id': job.id,
            'job_type': job.job_type,
            'start_time': job.start_time.isoformat(),
            'end_time': job.end_time.isoformat() if job.end_time else None,
            'error_message': job.error_message
        })
    
    # Check for negative balances in clearing account
    # This would involve querying QBO API for the clearing account balance
    # and comparing with expected balance based on Stripe transactions
    
    return issues
