"""
Handles OAuth2 integration with Stripe and QuickBooks Online.
"""
from datetime import datetime, timedelta
from typing import Optional
import stripe
import requests
from fastapi import APIRouter, Depends, HTTPException, status, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from . import models, config
from .auth import get_current_user
from .main import get_db
from pydantic import BaseModel

router = APIRouter(prefix="/integrations", tags=["integrations"])

# Initialize Stripe
stripe.api_version = "2022-08-01"

class IntegrationStatus(BaseModel):
    stripe_connected: bool = False
    quickbooks_connected: bool = False
    last_sync: Optional[datetime] = None

@router.get("/status", response_model=IntegrationStatus)
async def get_integration_status(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Check which integrations are connected for the current user's organization."""
    org_id = current_user.org_id
    
    # Check Stripe connection
    stripe_account = (
        db.query(models.StripeAccount)
        .filter_by(org_id=org_id)
        .first()
    )
    qb_account = (
        db.query(models.QuickBooksAccount)
        .filter_by(org_id=org_id)
        .first()
    )
    
    # Get last sync time
    last_sync = stripe_account.last_sync_time if stripe_account else None
    
    return {
        "stripe_connected": stripe_account is not None,
        "quickbooks_connected": qb_account is not None,
        "last_sync": last_sync
    }

@router.get("/stripe/connect")
async def connect_stripe(
    current_user: models.User = Depends(get_current_user)
):
    ""
    Initiate Stripe OAuth flow.
    Redirects to Stripe's OAuth page to connect an account.
    """
    if not config.STRIPE_CLIENT_ID:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Stripe integration is not properly configured on the server."
        )
    
    # Generate a state parameter to prevent CSRF
    state = f"org_{current_user.org_id}"
    
    # Build the Stripe OAuth URL
    params = {
        "response_type": "code",
        "client_id": config.STRIPE_CLIENT_ID,
        "scope": "read_write",
        "redirect_uri": config.STRIPE_REDIRECT_URI,
        "state": state,
    }
    
    url = "https://connect.stripe.com/oauth/authorize?"
    url += "&".join(f"{k}={v}" for k, v in params.items())
    
    return RedirectResponse(url=url)

@router.get("/stripe/callback")
async def stripe_callback(
    code: str,
    state: str,
    error: Optional[str] = None,
    error_description: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """Handle OAuth callback from Stripe."""
    if error:
        return RedirectResponse(f"{config.FRONTEND_URL}/settings?stripe_error={error}")
    
    # Verify state matches expected format (org_123)
    if not state.startswith("org_"):
        return RedirectResponse(f"{config.FRONTEND_URL}/settings?error=invalid_state")
    
    try:
        org_id = int(state[4:])  # Extract org_id from state
    except ValueError:
        return RedirectResponse(f"{config.FRONTEND_URL}/settings?error=invalid_state")
    
    # Exchange authorization code for access token
    try:
        response = stripe.OAuth.token(
            grant_type="authorization_code",
            code=code,
        )
    except stripe.oauth_error.OAuthError as e:
        return RedirectResponse(
            f"{config.FRONTEND_URL}/settings?stripe_error={str(e)}"
        )
    
    # Save the Stripe account details
    stripe_account = models.StripeAccount(
        org_id=org_id,
        stripe_account_id=response["stripe_user_id"],
        access_token=response["access_token"],
        refresh_token=response.get("refresh_token"),
        last_sync_time=datetime.utcnow()
    )
    
    # Update existing record or create new one
    existing = db.query(models.StripeAccount).filter_by(org_id=org_id).first()
    if existing:
        existing.access_token = stripe_account.access_token
        existing.refresh_token = stripe_account.refresh_token
        existing.stripe_account_id = stripe_account.stripe_account_id
    else:
        db.add(stripe_account)
    
    db.commit()
    
    return RedirectResponse(f"{config.FRONTEND_URL}/settings?stripe_connected=true")

@router.get("/quickbooks/connect")
async def connect_quickbooks(
    current_user: models.User = Depends(get_current_user)
):
    """
    Initiate QuickBooks OAuth flow.
    Redirects to Intuit's OAuth page to connect an account.
    """
    if not config.QBO_CLIENT_ID or not config.QBO_CLIENT_SECRET:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="QuickBooks integration is not properly configured on the server."
        )
    
    # Generate a state parameter to prevent CSRF
    state = f"org_{current_user.org_id}"
    
    # Build the QuickBooks OAuth URL
    params = {
        "client_id": config.QBO_CLIENT_ID,
        "response_type": "code",
        "scope": "com.intuit.quickbooks.accounting openid profile email phone address",
        "redirect_uri": config.QBO_REDIRECT_URI,
        "state": state,
    }
    
    url = "https://appcenter.intuit.com/connect/oauth2?"
    url += "&".join(f"{k}={v}" for k, v in params.items())
    
    return RedirectResponse(url=url)

@router.get("/quickbooks/callback")
async def quickbooks_callback(
    code: str,
    state: str,
    realmId: str,
    error: Optional[str] = None,
    error_description: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """Handle OAuth callback from QuickBooks."""
    if error:
        return RedirectResponse(
            f"{config.FRONTEND_URL}/settings?quickbooks_error={error}"
        )
    
    # Verify state matches expected format (org_123)
    if not state.startswith("org_"):
        return RedirectResponse(f"{config.FRONTEND_URL}/settings?error=invalid_state")
    
    try:
        org_id = int(state[4:])  # Extract org_id from state
    except ValueError:
        return RedirectResponse(f"{config.FRONTEND_URL}/settings?error=invalid_state")
    
    # Exchange authorization code for access token
    token_url = "https://oauth.platform.intuit.com/oauth2/v1/tokens/bearer"
    auth = (config.QBO_CLIENT_ID, config.QBO_CLIENT_SECRET)
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": config.QBO_REDIRECT_URI
    }
    
    try:
        response = requests.post(token_url, auth=auth, data=data)
        response.raise_for_status()
        token_data = response.json()
    except requests.RequestException as e:
        return RedirectResponse(
            f"{config.FRONTEND_URL}/settings?quickbooks_error=token_exchange_failed"
        )
    
    # Calculate token expiry time
    expires_in = token_data.get("expires_in", 3600)  # Default to 1 hour if not provided
    token_expiry = datetime.utcnow() + timedelta(seconds=expires_in)
    
    # Save the QuickBooks account details
    qb_account = models.QuickBooksAccount(
        org_id=org_id,
        realm_id=realmId,
        access_token=token_data["access_token"],
        refresh_token=token_data["refresh_token"],
        token_expiry=token_expiry
    )
    
    # Update existing record or create new one
    existing = db.query(models.QuickBooksAccount).filter_by(org_id=org_id).first()
    if existing:
        existing.access_token = qb_account.access_token
        existing.refresh_token = qb_account.refresh_token
        existing.realm_id = qb_account.realm_id
        existing.token_expiry = qb_account.token_expiry
    else:
        db.add(qb_account)
    
    db.commit()
    
    return RedirectResponse(f"{config.FRONTEND_URL}/settings?quickbooks_connected=true")

@router.post("/disconnect/{service}")
async def disconnect_service(
    service: str,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Disconnect an integration."""
    org_id = current_user.org_id
    
    if service.lower() == "stripe":
        # Delete Stripe account
        db.query(models.StripeAccount).filter_by(org_id=org_id).delete()
        db.commit()
        return {"status": "success", "message": "Stripe account disconnected"}
    
    elif service.lower() in ["quickbooks", "qbo"]:
        # Delete QuickBooks account
        db.query(models.QuickBooksAccount).filter_by(org_id=org_id).delete()
        db.commit()
        return {"status": "success", "message": "QuickBooks account disconnected"}
    
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"Unknown service: {service}"
    )
