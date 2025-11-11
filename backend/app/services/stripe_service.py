import stripe
from datetime import datetime, timezone
from . import qbo_service  # if needed later
from ..config import settings
from ..cache import cache
import types

stripe.api_key = settings.STRIPE_API_KEY

def get_balance_transaction(bt_id: str):
    # cache key
    k = f"stripe:bt:{bt_id}"
    cached = cache.get_json(k)
    if cached is not None:
        # return minimal namespace with needed fields
        return types.SimpleNamespace(**cached)
    try:
        obj = stripe.BalanceTransaction.retrieve(bt_id)
        data = {}
        try:
            # minimize stored payload
            fee = getattr(obj, "fee", None)
            if fee is None and hasattr(obj, "get"):
                fee = obj.get("fee")
            data = {"fee": fee}
        except Exception:
            data = {"fee": None}
        cache.set_json(k, data, settings.STRIPE_BT_CACHE_TTL)
        return types.SimpleNamespace(**data)
    except Exception as e:
        print(f"BT fetch error {bt_id}: {e}")
        return None

def get_customer(cust_id: str):
    k = f"stripe:cust:{cust_id}"
    cached = cache.get_json(k)
    if cached is not None:
        return cached
    try:
        obj = stripe.Customer.retrieve(cust_id)
        # Convert to dict for consistent consumers
        data = {}
        try:
            if hasattr(obj, "to_dict"):
                data = obj.to_dict()  # type: ignore[attr-defined]
            elif hasattr(obj, "__iter__"):
                # try dict cast if mapping-like
                data = dict(obj)  # type: ignore[arg-type]
            else:
                # best-effort minimal fields
                data = {
                    "id": getattr(obj, "id", None),
                    "name": getattr(obj, "name", None),
                    "email": getattr(obj, "email", None),
                }
        except Exception:
            data = {
                "id": getattr(obj, "id", None),
                "name": getattr(obj, "name", None),
                "email": getattr(obj, "email", None),
            }
        cache.set_json(k, data, settings.STRIPE_CUSTOMER_CACHE_TTL)
        return data
    except Exception as e:
        print(f"Customer fetch error {cust_id}: {e}")
        return None

def list_charges_since(dt: datetime):
    ts = int(dt.replace(tzinfo=timezone.utc).timestamp())
    return [c for c in stripe.Charge.list(created={"gte": ts}).auto_paging_iter()]

def list_refunds_since(dt: datetime):
    ts = int(dt.replace(tzinfo=timezone.utc).timestamp())
    return [r for r in stripe.Refund.list(created={"gte": ts}).auto_paging_iter()]

def list_payouts_since(dt: datetime):
    ts = int(dt.replace(tzinfo=timezone.utc).timestamp())
    return [p for p in stripe.Payout.list(created={"gte": ts}).auto_paging_iter()]
