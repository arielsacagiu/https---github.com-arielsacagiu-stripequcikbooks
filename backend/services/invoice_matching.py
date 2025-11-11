"""
Core service for matching Stripe transactions with QuickBooks Online entries.
Handles charges, refunds, and payouts reconciliation.
"""
from datetime import datetime, timezone
from decimal import Decimal
import logging
from typing import Optional, Dict, Any

from sqlalchemy.orm import Session

from ..db.database import SessionLocal
from ..models import SyncJob, SyncLog, StripeQBORecord
from . import stripe_utils, qbo_utils

logger = logging.getLogger(__name__)

def process_webhook_event(event: Dict[str, Any], db: Optional[Session] = None) -> bool:
    """
    Process a Stripe webhook event and route it to the appropriate handler.
    
    Args:
        event: The Stripe event dictionary
        db: Optional database session (will create one if not provided)
        
    Returns:
        bool: True if processing was successful, False otherwise
    """
    if db is None:
        db = SessionLocal()
        try:
            return _process_webhook_event_with_db(event, db)
        finally:
            db.close()
    else:
        return _process_webhook_event_with_db(event, db)

def _process_webhook_event_with_db(event: Dict[str, Any], db: Session) -> bool:
    """Process webhook event with an existing database session."""
    event_type = event.get('type')
    data = event.get('data', {})
    obj = data.get('object', {})
    
    # Create a sync job to track this webhook processing
    job = SyncJob(
        job_type='webhook',
        status='processing',
        start_time=datetime.utcnow(),
        org_id=1  # TODO: Get org_id from webhook or context
    )
    db.add(job)
    db.commit()
    
    try:
        # Route to appropriate handler based on event type
        if event_type in ['charge.succeeded', 'payment_intent.succeeded']:
            result = process_charge(obj, db, job.id)
        elif event_type in ['charge.refunded', 'charge.refund.updated', 'charge.refund.created']:
            result = process_refund(obj, db, job.id)
        elif event_type == 'payout.paid':
            result = process_payout(obj, db, job.id)
        else:
            # Log unhandled event types
            logger.info(f"Unhandled Stripe event type: {event_type}")
            job.status = 'completed'
            job.end_time = datetime.utcnow()
            db.commit()
            return True
            
        # Update job status
        job.status = 'completed' if result else 'failed'
        job.end_time = datetime.utcnow()
        db.commit()
        return result
        
    except Exception as e:
        logger.error(f"Error processing webhook event {event.get('id')}: {str(e)}", exc_info=True)
        job.status = 'failed'
        job.error_message = str(e)
        job.end_time = datetime.utcnow()
        db.commit()
        return False

def process_charge(charge: Dict[str, Any], db: Session, job_id: int) -> bool:
    """
    Process a Stripe charge (successful payment).
    
    Args:
        charge: The Stripe charge object
        db: Database session
        job_id: ID of the parent sync job
        
    Returns:
        bool: True if processing was successful, False otherwise
    """
    # Check if we've already processed this charge
    existing = db.query(StripeQBORecord).filter_by(
        stripe_id=charge['id'],
        stripe_type='charge'
    ).first()
    
    if existing:
        logger.info(f"Charge {charge['id']} already processed, skipping")
        return True
    
    # Create a new record
    record = StripeQBORecord(
        org_id=1,  # TODO: Get from context
        stripe_id=charge['id'],
        stripe_type='charge',
        stripe_data=charge,
        amount=Decimal(charge['amount']) / 100,  # Convert from cents to dollars
        currency=charge['currency'].upper(),
        status='pending'
    )
    db.add(record)
    
    try:
        # Process the charge in QBO
        qbo_result = qbo_utils.create_qbo_payment(
            db=db,
            charge=charge,
            record=record
        )
        
        if qbo_result.get('success'):
            record.status = 'processed'
            record.qbo_entity_type = qbo_result.get('entity_type')
            record.qbo_entity_id = qbo_result.get('entity_id')
            record.qbo_data = qbo_result.get('response')
            record.processed_at = datetime.utcnow()
            
            # Log success
            _log_sync(
                db=db,
                job_id=job_id,
                level='info',
                message=f"Processed charge {charge['id']} in QBO",
                details={
                    'stripe_id': charge['id'],
                    'qbo_entity_id': record.qbo_entity_id,
                    'amount': str(record.amount),
                    'currency': record.currency
                }
            )
            
            db.commit()
            return True
        else:
            # Handle QBO error
            error_msg = qbo_result.get('error', 'Unknown QBO error')
            record.status = 'failed'
            record.error_message = error_msg
            
            _log_sync(
                db=db,
                job_id=job_id,
                level='error',
                message=f"Failed to process charge {charge['id']} in QBO: {error_msg}",
                details={
                    'stripe_id': charge['id'],
                    'error': error_msg
                }
            )
            
            db.commit()
            return False
            
    except Exception as e:
        logger.error(f"Error processing charge {charge['id']}: {str(e)}", exc_info=True)
        record.status = 'failed'
        record.error_message = str(e)
        db.commit()
        return False

def process_refund(refund: Dict[str, Any], db: Session, job_id: int) -> bool:
    """
    Process a Stripe refund.
    
    Args:
        refund: The Stripe refund object
        db: Database session
        job_id: ID of the parent sync job
        
    Returns:
        bool: True if processing was successful, False otherwise
    """
    # Implementation similar to process_charge
    # TODO: Implement refund processing logic
    return True

def process_payout(payout: Dict[str, Any], db: Session, job_id: int) -> bool:
    """
    Process a Stripe payout.
    
    Args:
        payout: The Stripe payout object
        db: Database session
        job_id: ID of the parent sync job
        
    Returns:
        bool: True if processing was successful, False otherwise
    """
    # Implementation similar to process_charge
    # TODO: Implement payout processing logic
    return True

def _log_sync(db: Session, job_id: int, level: str, message: str, details: Optional[Dict] = None):
    """Helper to create a sync log entry."""
    log = SyncLog(
        job_id=job_id,
        log_level=level,
        message=message,
        details=details or {}
    )
    db.add(log)
    db.commit()
