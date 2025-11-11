from decimal import Decimal
from typing import Dict, Any, List

import stripe
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Organization, StripeQBORecord, SyncException, SyncExceptionType

stripe.api_key = settings.STRIPE_API_KEY


def _list_balance_transactions_for_payout(payout_id: str) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    params = {"payout": payout_id, "limit": 100}
    resp = stripe.BalanceTransaction.list(**params)
    items.extend(resp.data)
    while getattr(resp, "has_more", False):
        last_id = items[-1]["id"]
        resp = stripe.BalanceTransaction.list(payout=payout_id, limit=100, starting_after=last_id)
        items.extend(resp.data)
    return items


def reconcile_payout(db: Session, org: Organization, payout_id: str) -> Dict[str, Any]:
    # Fetch payout
    po = stripe.Payout.retrieve(payout_id)
    payout_amount = Decimal(po["amount"]) / 100
    payout_currency = (po.get("currency") or "usd").lower()

    # Balance transactions composing this payout
    bts = _list_balance_transactions_for_payout(payout_id)

    totals = {
        "gross_sales": Decimal("0"),
        "refunds": Decimal("0"),
        "fees": Decimal("0"),
        "net": Decimal("0"),
    }
    sources: List[Dict[str, Any]] = []

    for bt in bts:
        amount = Decimal(bt["amount"]) / 100
        fee = Decimal(bt.get("fee") or 0) / 100
        net = Decimal(bt.get("net") if bt.get("net") is not None else (bt["amount"] - (bt.get("fee") or 0))) / 100
        btype = bt.get("type")
        totals["fees"] += fee
        totals["net"] += net
        if btype in ("charge", "payment") and amount > 0:
            totals["gross_sales"] += amount
        elif btype in ("refund", "payment_refund", "charge_refund") and amount < 0:
            totals["refunds"] += -amount
        # Collect source ids for coverage check
        src = bt.get("source")
        if isinstance(src, dict) and src.get("id"):
            sources.append({"type": btype, "id": src["id"]})
        elif isinstance(src, str):
            sources.append({"type": btype, "id": src})

    # Coverage check against our DB
    missing_sources = []
    covered = 0
    for s in sources:
        sid = s["id"]
        rec = db.query(StripeQBORecord).filter_by(org_id=org.id, stripe_id=sid).first()
        if rec:
            covered += 1
        else:
            # Only flag charges/refunds for now
            if s["type"] in ("charge", "payment", "refund", "payment_refund", "charge_refund"):
                missing_sources.append(sid)

    payout_rec = db.query(StripeQBORecord).filter_by(org_id=org.id, stripe_id=payout_id, type="payout").first()
    payout_posted = bool(payout_rec)

    # Create exceptions if needed (idempotent-ish; do not duplicate same note)
    if not payout_posted:
        db.add(SyncException(
            org_id=org.id,
            type=SyncExceptionType.MISSING_PAYOUT,
            message=f"Payout {payout_id} not posted to QBO",
            stripe_object_id=payout_id,
        ))
    for sid in missing_sources[:50]:  # cap to avoid flooding
        db.add(SyncException(
            org_id=org.id,
            type=SyncExceptionType.UNMATCHED_INVOICE,
            message=f"Stripe object {sid} in payout {payout_id} not yet recorded",
            stripe_object_id=sid,
        ))
    if not payout_posted or missing_sources:
        db.commit()

    fx_diff = payout_amount - totals["net"]
    return {
        "payout_id": payout_id,
        "currency": payout_currency,
        "stripe": {
            "payout_amount": float(payout_amount),
            "gross_sales": float(totals["gross_sales"]),
            "refunds": float(totals["refunds"]),
            "fees": float(totals["fees"]),
            "net": float(totals["net"]),
            "fx_diff": float(fx_diff),
        },
        "qbo": {
            "payout_posted": payout_posted,
            "payout_qbo_id": payout_rec.qbo_id if payout_rec else None,
            "covered_sources": covered,
            "total_sources": len(sources),
            "missing_sources": missing_sources,
        },
    }
