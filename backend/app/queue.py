import os
import redis
from rq import Queue
try:
    from rq.retry import Retry  # type: ignore
except Exception:
    class Retry:  # fallback stub
        def __init__(self, *args, **kwargs):
            pass

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
_redis = redis.from_url(REDIS_URL)
queue = Queue("default", connection=_redis, default_timeout=600)


def enqueue_charge(org_id: int, obj: dict):
    from .services import invoice_matching
    stripe_id = (obj or {}).get("id") or "unknown"
    job_id = f"charge:{org_id}:{stripe_id}"
    return queue.enqueue(
        invoice_matching.process_charge_bg,
        org_id,
        obj,
        job_id=job_id,
        retry=Retry(max=5, interval=[10, 30, 120, 300, 600]),
        failure_ttl=86400,
    )


def enqueue_refund(org_id: int, obj: dict):
    from .services import invoice_matching
    stripe_id = (obj or {}).get("id") or "unknown"
    job_id = f"refund:{org_id}:{stripe_id}"
    return queue.enqueue(
        invoice_matching.process_refund_bg,
        org_id,
        obj,
        job_id=job_id,
        retry=Retry(max=5, interval=[10, 30, 120, 300, 600]),
        failure_ttl=86400,
    )


def enqueue_payout(org_id: int, obj: dict):
    from .services import invoice_matching
    stripe_id = (obj or {}).get("id") or "unknown"
    job_id = f"payout:{org_id}:{stripe_id}"
    return queue.enqueue(
        invoice_matching.process_payout_bg,
        org_id,
        obj,
        job_id=job_id,
        retry=Retry(max=5, interval=[10, 30, 120, 300, 600]),
        failure_ttl=86400,
    )
