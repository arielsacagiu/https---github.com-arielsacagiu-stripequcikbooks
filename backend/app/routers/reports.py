from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from ..deps import get_current_user, get_db
from ..services import reporting_service
from ..models import StripeQBORecord, SyncException

router = APIRouter(prefix="/reports", tags=["reports"])

@router.get("/summary")
def summary(current_user=Depends(get_current_user),
            db: Session = Depends(get_db)):
    org_id = current_user.org_id
    total = db.query(StripeQBORecord).filter_by(org_id=org_id).count()
    unmatched = db.query(SyncException).filter_by(org_id=org_id, resolved=False).count()
    return {
        "total_transactions": total,
        "open_exceptions": unmatched,
    }

@router.get("/payouts")
def list_payouts(start_date: str = None,
                 end_date: str = None,
                 current_user=Depends(get_current_user),
                 db: Session = Depends(get_db)):
    from datetime import datetime, timedelta, timezone
    org_id = current_user.org_id
    # Default window: last 30 days
    if end_date:
        end_dt = datetime.strptime(end_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    else:
        end_dt = datetime.now(timezone.utc)
    if start_date:
        start_dt = datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    else:
        start_dt = end_dt - timedelta(days=30)

    q = db.query(StripeQBORecord).filter(
        StripeQBORecord.org_id == org_id,
        StripeQBORecord.type == "payout",
        StripeQBORecord.created_at >= start_dt,
        StripeQBORecord.created_at <= end_dt,
    ).order_by(StripeQBORecord.created_at.desc())

    rows = q.all()
    return [
        {
            "id": r.id,
            "stripe_id": r.stripe_id,
            "qbo_id": r.qbo_id,
            "amount": r.amount,
            "currency": r.currency,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/payouts/{payout_id}/reconcile")
def reconcile_payout(payout_id: str,
                     current_user=Depends(get_current_user),
                     db: Session = Depends(get_db)):
    from ..models import Organization
    org: Organization = db.get(Organization, current_user.org_id)
    return reporting_service.reconcile_payout(db, org, payout_id)
