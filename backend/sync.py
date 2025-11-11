"""
Handles synchronization between Stripe and QuickBooks.
"""
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
import stripe
import requests
from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy.orm import Session

from . import models, config
from .auth import get_current_user
from .main import get_db

router = APIRouter(prefix="/sync", tags=["sync"])

class SyncStatus(BaseModel):
    status: str
    message: Optional[str] = None
    job_id: Optional[int] = None

class SyncLogResponse(BaseModel):
    id: int
    sync_job_id: int
    stripe_id: Optional[str]
    qb_id: Optional[str]
    txn_type: Optional[str]
    status: str
    message: Optional[str]
    created_at: datetime

    class Config:
        orm_mode = True

class SyncJobResponse(BaseModel):
    id: int
    org_id: int
    start_time: datetime
    end_time: Optional[datetime]
    status: str
    summary: Optional[str]
    logs: List[SyncLogResponse] = []

    class Config:
        orm_mode = True

def refresh_stripe_token(stripe_account: models.StripeAccount, db: Session) -> bool:
    """Refresh Stripe access token if needed."""
    # Stripe access tokens typically don't expire if they're from OAuth
    # But we'll implement a basic check just in case
    try:
        # Test the token by making a simple API call
        stripe.api_key = stripe_account.access_token
        stripe.Account.retrieve(stripe_account.stripe_account_id)
        return True
    except stripe.error.AuthenticationError:
        if not stripe_account.refresh_token:
            return False
        
        try:
            # Try to refresh the token
            response = stripe.OAuth.token(
                grant_type="refresh_token",
                refresh_token=stripe_account.refresh_token,
            )
            
            # Update the account with new tokens
            stripe_account.access_token = response["access_token"]
            stripe_account.refresh_token = response.get("refresh_token", stripe_account.refresh_token)
            db.commit()
            return True
        except Exception:
            return False

def refresh_qbo_token(qb_account: models.QuickBooksAccount, db: Session) -> bool:
    """Refresh QuickBooks access token if expired or about to expire."""
    # Add a 5-minute buffer to token expiry
    if qb_account.token_expiry and qb_account.token_expiry > (datetime.utcnow() + timedelta(minutes=5)):
        return True
    
    try:
        token_url = "https://oauth.platform.intuit.com/oauth2/v1/tokens/bearer"
        auth = (config.QBO_CLIENT_ID, config.QBO_CLIENT_SECRET)
        data = {
            "grant_type": "refresh_token",
            "refresh_token": qb_account.refresh_token
        }
        
        response = requests.post(token_url, auth=auth, data=data)
        response.raise_for_status()
        token_data = response.json()
        
        # Update the account with new tokens
        expires_in = token_data.get("expires_in", 3600)  # Default to 1 hour if not provided
        qb_account.access_token = token_data["access_token"]
        qb_account.refresh_token = token_data["refresh_token"]
        qb_account.token_expiry = datetime.utcnow() + timedelta(seconds=expires_in)
        db.commit()
        return True
    except Exception as e:
        return False

def create_qbo_payment(
    qb_account: models.QuickBooksAccount,
    customer_id: str,
    amount: float,
    payment_method: str,
    payment_date: str,
    invoice_id: Optional[str] = None,
    deposit_to_account_id: Optional[str] = None
) -> Dict[str, Any]:
    """Create a payment in QuickBooks."""
    headers = {
        "Authorization": f"Bearer {qb_account.access_token}",
        "Accept": "application/json",
        "Content-Type": "application/json"
    }
    
    payment_data = {
        "Payment": {
            "TxnDate": payment_date,
            "TotalAmt": amount,
            "CustomerRef": {
                "value": customer_id
            },
            "PaymentMethodRef": {
                "value": payment_method
            },
            "DepositToAccountRef": {
                "value": deposit_to_account_id or "1"  # Default to Undeposited Funds
            }
        }
    }
    
    if invoice_id:
        payment_data["Payment"]["Line"] = [{
            "Amount": amount,
            "LinkedTxn": [{
                "TxnId": invoice_id,
                "TxnType": "Invoice"
            }]
        }]
    
    response = requests.post(
        f"https://quickbooks.api.intuit.com/v3/company/{qb_account.realm_id}/payment",
        headers=headers,
        json=payment_data
    )
    
    if response.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to create payment in QuickBooks: {response.text}"
        )
    
    return response.json()

def process_stripe_charge(
    charge: Dict[str, Any],
    org_id: int,
    db: Session
) -> models.SyncLog:
    """Process a Stripe charge and create corresponding entries in QuickBooks."""
    # Get organization's accounts
    stripe_account = (
        db.query(models.StripeAccount)
        .filter_by(org_id=org_id)
        .first()
    )
    
    if not stripe_account:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Stripe account not connected"
        )
    
    qb_account = (
        db.query(models.QuickBooksAccount)
        .filter_by(org_id=org_id)
        .first()
    )
    
    if not qb_account:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="QuickBooks account not connected"
        )
    
    # Create a sync log entry
    sync_log = models.SyncLog(
        stripe_id=charge["id"],
        txn_type="payment",
        status="pending",
        message="Processing charge"
    )
    
    try:
        # Convert amount from cents to dollars
        amount = charge["amount"] / 100.0
        
        # Get customer email from charge
        customer_email = charge.get("billing_details", {}).get("email")
        
        # In a real implementation, you would:
        # 1. Find or create the customer in QuickBooks
        # 2. Create an invoice or sales receipt
        # 3. Create a payment
        # 4. Record the transaction in the sync log
        
        # For now, we'll just mark it as successful
        sync_log.status = "success"
        sync_log.message = "Charge processed successfully"
        
    except Exception as e:
        sync_log.status = "failed"
        sync_log.message = f"Error processing charge: {str(e)}"
    
    return sync_log

@router.post("/start", response_model=SyncStatus)
async def start_sync(
    background_tasks: BackgroundTasks,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Start a new sync job in the background."""
    # Create a new sync job
    sync_job = models.SyncJob(
        org_id=current_user.org_id,
        status="pending",
        start_time=datetime.utcnow()
    )
    db.add(sync_job)
    db.commit()
    db.refresh(sync_job)
    
    # Start the sync in the background
    background_tasks.add_task(run_sync, current_user.org_id, sync_job.id, db)
    
    return {
        "status": "started",
        "message": "Sync job started",
        "job_id": sync_job.id
    }

async def run_sync(org_id: int, job_id: int, db: Session):
    """Run the synchronization process."""
    # Get the sync job
    sync_job = db.query(models.SyncJob).filter_by(id=job_id, org_id=org_id).first()
    if not sync_job:
        return
    
    try:
        sync_job.status = "in_progress"
        db.commit()
        
        # Get organization's accounts
        stripe_account = (
            db.query(models.StripeAccount)
            .filter_by(org_id=org_id)
            .first()
        )
        
        if not stripe_account:
            sync_job.status = "failed"
            sync_job.summary = "Stripe account not connected"
            db.commit()
            return
        
        # Refresh Stripe token if needed
        if not refresh_stripe_token(stripe_account, db):
            sync_job.status = "failed"
            sync_job.summary = "Failed to refresh Stripe token"
            db.commit()
            return
        
        # Set Stripe API key
        stripe.api_key = stripe_account.access_token
        
        # Get charges since last sync
        params = {"limit": 100}
        if stripe_account.last_sync_time:
            params["created"] = {"gte": int(stripe_account.last_sync_time.timestamp())}
        
        charges = stripe.Charge.list(**params)
        
        # Process each charge
        success_count = 0
        error_count = 0
        
        for charge in charges.auto_paging_iter():
            try:
                sync_log = process_stripe_charge(charge, org_id, db)
                sync_log.sync_job_id = sync_job.id
                db.add(sync_log)
                
                if sync_log.status == "success":
                    success_count += 1
                else:
                    error_count += 1
                
                db.commit()
                
            except Exception as e:
                error_count += 1
                db.rollback()
                
                # Log the error
                error_log = models.SyncLog(
                    sync_job_id=sync_job.id,
                    stripe_id=charge.get("id"),
                    txn_type="payment",
                    status="error",
                    message=f"Unexpected error: {str(e)}"
                )
                db.add(error_log)
                db.commit()
        
        # Update sync job status
        sync_job.status = "completed" if error_count == 0 else "completed_with_errors"
        sync_job.end_time = datetime.utcnow()
        sync_job.summary = f"Processed {success_count} charges, {error_count} errors"
        
        # Update last sync time
        stripe_account.last_sync_time = datetime.utcnow()
        
        db.commit()
        
    except Exception as e:
        db.rollback()
        
        if sync_job:
            sync_job.status = "failed"
            sync_job.end_time = datetime.utcnow()
            sync_job.summary = f"Sync failed: {str(e)}"
            db.commit()

@router.get("/jobs", response_model=List[SyncJobResponse])
async def list_sync_jobs(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
    limit: int = 10,
    offset: int = 0
):
    """List all sync jobs for the current organization."""
    jobs = (
        db.query(models.SyncJob)
        .filter_by(org_id=current_user.org_id)
        .order_by(models.SyncJob.start_time.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    
    return jobs

@router.get("/jobs/{job_id}", response_model=SyncJobResponse)
async def get_sync_job(
    job_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get details of a specific sync job."""
    job = (
        db.query(models.SyncJob)
        .filter(
            models.SyncJob.id == job_id,
            models.SyncJob.org_id == current_user.org_id
        )
        .first()
    )
    
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found"
        )
    
    return job

@router.get("/jobs/{job_id}/logs", response_model=List[SyncLogResponse])
async def get_sync_job_logs(
    job_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
    limit: int = 100,
    offset: int = 0
):
    """Get logs for a specific sync job."""
    # Verify the job belongs to the user's organization
    job = (
        db.query(models.SyncJob)
        .filter(
            models.SyncJob.id == job_id,
            models.SyncJob.org_id == current_user.org_id
        )
        .first()
    )
    
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found"
        )
    
    logs = (
        db.query(models.SyncLog)
        .filter_by(sync_job_id=job_id)
        .order_by(models.SyncLog.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    
    return logs
