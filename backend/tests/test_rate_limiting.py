from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.middleware import SlowAPIMiddleware
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.rate_limit import key_org_or_ip


def create_app_with_limiter(limit_str: str = "2/second", key_func=get_remote_address):
    app = FastAPI()
    limiter = Limiter(key_func=key_func)
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.add_middleware(SlowAPIMiddleware)

    @app.get("/limited")
    @limiter.limit(limit_str)
    def limited(request: Request):
        return {"ok": True}

    return app


def test_ip_rate_limit_basic():
    app = create_app_with_limiter("2/second", key_func=get_remote_address)
    client = TestClient(app)

    r1 = client.get("/limited")
    assert r1.status_code == 200
    # some slowapi versions only attach headers on 429; validate status codes
    r2 = client.get("/limited")
    assert r2.status_code == 200
    r3 = client.get("/limited")
    assert r3.status_code == 429
    # optional headers may be present depending on handler implementation
    # at minimum we should get JSON error payload
    assert r3.headers.get("content-type", "").startswith("application/json")


def test_org_scoped_rate_limit_uses_stripe_account_header():
    app = create_app_with_limiter("2/second", key_func=key_org_or_ip)
    client = TestClient(app)

    h1 = {"Stripe-Account": "acct_1"}
    h2 = {"Stripe-Account": "acct_2"}

    # acct_1 hits
    assert client.get("/limited", headers=h1).status_code == 200
    assert client.get("/limited", headers=h1).status_code == 200
    # 3rd for acct_1 should be limited
    assert client.get("/limited", headers=h1).status_code == 429

    # acct_2 should still have its own bucket
    assert client.get("/limited", headers=h2).status_code == 200
