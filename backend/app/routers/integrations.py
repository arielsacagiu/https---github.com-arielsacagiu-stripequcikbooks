from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from ..deps import get_current_user, get_db
from ..models import StripeAccount, QuickBooksAccount

router = APIRouter(prefix="/integrations", tags=["integrations"])

@router.get("/accounts")
def list_accounts(current_user=Depends(get_current_user),
                  db: Session = Depends(get_db)):
    sa = db.query(StripeAccount).filter_by(org_id=current_user.org_id).first()
    qa = db.query(QuickBooksAccount).filter_by(org_id=current_user.org_id).first()
    return {
        "stripe_connected": bool(sa and sa.connected),
        "qbo_connected": bool(qa and qa.connected),
    }

@router.delete("/stripe")
def disconnect_stripe(current_user=Depends(get_current_user),
                      db: Session = Depends(get_db)):
    sa = db.query(StripeAccount).filter_by(org_id=current_user.org_id).first()
    if not sa or not sa.connected:
        raise HTTPException(400, "Not connected")
    sa.connected = False
    sa.access_token = None
    sa.refresh_token = None
    db.commit()
    return {"detail": "Stripe disconnected"}


@router.post("/stripe/config")
def configure_stripe(account_id: str = "", webhook_secret: str = "",
                     current_user=Depends(get_current_user),
                     db: Session = Depends(get_db)):
    sa = db.query(StripeAccount).filter_by(org_id=current_user.org_id).first()
    if not sa:
        sa = StripeAccount(org_id=current_user.org_id)
        db.add(sa)
    if account_id:
        sa.stripe_account_id = account_id
    if webhook_secret:
        sa.webhook_secret = webhook_secret
    sa.connected = bool(sa.stripe_account_id)
    db.commit()
    return {
        "stripe_account_id": sa.stripe_account_id,
        "webhook_secret_set": bool(sa.webhook_secret),
        "connected": sa.connected,
    }

@router.delete("/qbo")
def disconnect_qbo(current_user=Depends(get_current_user),
                   db: Session = Depends(get_db)):
    qa = db.query(QuickBooksAccount).filter_by(org_id=current_user.org_id).first()
    if not qa or not qa.connected:
        raise HTTPException(400, "Not connected")
    qa.connected = False
    qa.access_token = None
    qa.refresh_token = None
    db.commit()
    return {"detail": "QBO disconnected"}
