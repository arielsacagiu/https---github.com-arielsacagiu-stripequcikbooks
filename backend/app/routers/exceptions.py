from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List
import stripe
from ..deps import get_current_user, get_db
from ..models import SyncException
from ..config import settings
from ..queue import enqueue_charge, enqueue_refund, enqueue_payout

router = APIRouter(prefix="/exceptions", tags=["exceptions"])

@router.get("")
def list_exceptions(current_user=Depends(get_current_user),
                    db: Session = Depends(get_db)):
    rows = db.query(SyncException).filter_by(
        org_id=current_user.org_id,
        resolved=False
    ).all()
    return rows

@router.post("/{ex_id}/resolve")
def resolve_exception(ex_id: int,
                      notes: str = "",
                      current_user=Depends(get_current_user),
                      db: Session = Depends(get_db)):
    ex = db.get(SyncException, ex_id)
    if not ex or ex.org_id != current_user.org_id:
        raise HTTPException(404, "Not found")
    ex.resolved = True
    ex.resolution_notes = notes
    db.commit()
    return {"status": "resolved"}


@router.post("/bulk_resolve")
def bulk_resolve(ids: List[int],
                 notes: str = "",
                 current_user=Depends(get_current_user),
                 db: Session = Depends(get_db)):
    rows = db.query(SyncException).filter(
        SyncException.id.in_(ids),
        SyncException.org_id == current_user.org_id,
        SyncException.resolved == False,
    ).all()
    for ex in rows:
        ex.resolved = True
        ex.resolution_notes = notes
    db.commit()
    return {"resolved": len(rows)}


@router.post("/{ex_id}/retry")
def retry_exception(ex_id: int,
                    current_user=Depends(get_current_user),
                    db: Session = Depends(get_db)):
    stripe.api_key = settings.STRIPE_API_KEY
    ex = db.get(SyncException, ex_id)
    if not ex or ex.org_id != current_user.org_id:
        raise HTTPException(404, "Not found")
    sid = (ex.stripe_object_id or "").strip()
    if not sid:
        raise HTTPException(400, "No Stripe object id on exception")
    if sid.startswith("po_"):
        try:
            obj = stripe.Payout.retrieve(sid)
        except Exception:
            raise HTTPException(400, "Stripe retrieval failed")
        enqueue_payout(ex.org_id, obj)
    elif sid.startswith("re_"):
        try:
            obj = stripe.Refund.retrieve(sid)
        except Exception:
            raise HTTPException(400, "Stripe retrieval failed")
        enqueue_refund(ex.org_id, obj)
    elif sid.startswith("ch_") or sid.startswith("pi_"):
        try:
            obj = stripe.Charge.retrieve(sid) if sid.startswith("ch_") else stripe.PaymentIntent.retrieve(sid, expand=["charges"])
        except Exception:
            raise HTTPException(400, "Stripe retrieval failed")
        enqueue_charge(ex.org_id, obj)
    else:
        raise HTTPException(400, "Unsupported Stripe id type")
    return {"status": "enqueued"}
