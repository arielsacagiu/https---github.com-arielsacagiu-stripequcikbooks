import os
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from typing import Callable

# Default limiter uses IP address
_storage_uri = os.getenv("REDIS_URL")  # optional; falls back to in-memory if None
try:
    limiter = Limiter(key_func=get_remote_address, storage_uri=_storage_uri)
except Exception:
    limiter = Limiter(key_func=get_remote_address)


def key_org_or_ip(request) -> str:
    # Prefer Stripe account header for org scoping, else IP
    acct = (
        request.headers.get("stripe-account")
        or request.headers.get("Stripe-Account")
        or request.headers.get("X-Stripe-Account")
    )
    if acct:
        return f"acct:{acct}"
    # Fallback to remote address used by default limiter
    return get_remote_address(request)


__all__ = [
    "limiter",
    "_rate_limit_exceeded_handler",
    "RateLimitExceeded",
    "key_org_or_ip",
]
