from fastapi import APIRouter, Request, HTTPException, BackgroundTasks, Depends
import stripe
from sqlalchemy.orm import Session
from ..config import settings
from ..rate_limit import limiter, key_org_or_ip
from ..database import SessionLocal
from ..models import Organization, StripeAccount
from ..services import invoice_matching
from ..queue import enqueue_charge, enqueue_refund, enqueue_payout
import structlog
logger = structlog.get_logger()

router = APIRouter(prefix="/webhook", tags=["stripe"])

stripe.api_key = settings.STRIPE_API_KEY

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

@router.post("/stripe")
@limiter.limit(lambda: settings.RATE_LIMIT_WEBHOOK, key_func=key_org_or_ip)
async def stripe_webhook(request: Request, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    payload = await request.body()
    sig = request.headers.get("stripe-signature")
    # Try default secret first
    event = None
    tried = []
    try:
        event = stripe.Webhook.construct_event(payload, sig, settings.STRIPE_WEBHOOK_SECRET)
        tried.append("default")
    except Exception:
        # Try known per-org secrets
        secrets = [s.webhook_secret for s in db.query(StripeAccount).filter(StripeAccount.webhook_secret != None).all()]
        for sec in secrets:
            try:
                event = stripe.Webhook.construct_event(payload, sig, sec)
                tried.append("org")
                break
            except Exception:
                continue
    if event is None:
        raise HTTPException(400, "Invalid signature")

    t = event["type"]
    obj = event["data"]["object"]
    acct = event.get("account") or request.headers.get("stripe-account") or request.headers.get("Stripe-Account")

    # Resolve org by Stripe account mapping
    org = None
    if acct:
        sa = db.query(StripeAccount).filter_by(stripe_account_id=acct).first()
        if sa:
            org = db.get(Organization, sa.org_id)
    if not org:
        # If single connected org exists, choose it; else fail
        candidates = db.query(StripeAccount).filter_by(connected=True).all()
        if len(candidates) == 1:
            org = db.get(Organization, candidates[0].org_id)
        else:
            org = db.query(Organization).first()
    if not org:
        raise HTTPException(500, "Org not configured")
    logger.info("webhook_received", event_type=t, stripe_account=acct, org_id=org.id)

    # Enqueue to persistent worker
    if t in ("charge.succeeded", "payment_intent.succeeded"):
        enqueue_charge(org.id, obj)
    elif t in ("refund.created", "refund.updated"):
        enqueue_refund(org.id, obj)
    elif t == "charge.refunded":
        # Event object is a Charge; dispatch each refund
        refunds = (obj.get("refunds") or {}).get("data", [])
        for r in refunds:
            enqueue_refund(org.id, r)
    elif t == "payout.paid":
        enqueue_payout(org.id, obj)
    logger.info("webhook_enqueued", event_type=t, org_id=org.id)
    return {"received": True}
