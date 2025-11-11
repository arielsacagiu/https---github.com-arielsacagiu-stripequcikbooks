from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from ..database import SessionLocal
from ..models import Organization
from . import stripe_service
from ..queue import enqueue_charge, enqueue_refund, enqueue_payout

def run_sync_for_org(org_id: int):
    db: Session = SessionLocal()
    org = db.get(Organization, org_id)
    if not org:
        db.close()
        return
    since = datetime.now(timezone.utc) - timedelta(days=1)
    charges = stripe_service.list_charges_since(since)
    for ch in charges:
        enqueue_charge(org.id, ch)

    refunds = stripe_service.list_refunds_since(since)
    for rf in refunds:
        enqueue_refund(org.id, rf)

    payouts = stripe_service.list_payouts_since(since)
    for po in payouts:
        enqueue_payout(org.id, po)

    db.close()
