from fastapi import FastAPI
from fastapi.testclient import TestClient
import types
from decimal import Decimal

from app.routers import stripe_webhook
from app.rate_limit import limiter, _rate_limit_exceeded_handler, RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from app.models import Organization, StripeQBORecord, StripeAccount, SyncException, SyncExceptionType
from app.services import invoice_matching


def create_test_app(db_session):
    app = FastAPI()
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.add_middleware(SlowAPIMiddleware)

    # Override DB dependency to use test session
    def _get_db_override():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[stripe_webhook.get_db] = _get_db_override
    app.include_router(stripe_webhook.router)
    return app


def test_webhook_charge_to_processing_matched_path(db_session, monkeypatch):
    app = create_test_app(db_session)
    client = TestClient(app)

    org = Organization(name="Org1")
    db_session.add(org)
    db_session.commit()
    db_session.refresh(org)

    # Run enqueue synchronously
    def fake_enqueue_charge(oid, obj):
        invoice_matching.process_charge(db_session, db_session.get(Organization, oid), obj)
        return types.SimpleNamespace(id="job")

    monkeypatch.setattr("app.routers.stripe_webhook.enqueue_charge", fake_enqueue_charge)

    def fake_construct_event(payload, sig, secret):
        return {
            "type": "charge.succeeded",
            "data": {
                "object": {
                    "id": "ch_int_1",
                    "amount": 1000,
                    "currency": "usd",
                    "metadata": {"qbo_invoice": "12345"},
                    "balance_transaction": "bt_1",
                }
            },
        }

    monkeypatch.setattr("stripe.Webhook.construct_event", lambda payload, sig, secret: fake_construct_event(payload, sig, secret))

    class DummyInv:
        Id = "INV1"
        CustomerRef = {"value": "C1"}

    monkeypatch.setattr(invoice_matching.qbo_service, "get_qbo_client", lambda *_: object())
    monkeypatch.setattr(invoice_matching.qbo_service, "find_invoice_by_number", lambda qb, num: DummyInv())
    monkeypatch.setattr(invoice_matching.qbo_service, "record_invoice_payment", lambda *a, **k: "PAY-1")
    monkeypatch.setattr(invoice_matching.qbo_service, "persist_tokens_if_changed", lambda *a, **k: None)

    class DummyBT:
        fee = 150

    monkeypatch.setattr(invoice_matching.stripe_service, "get_balance_transaction", lambda _id: DummyBT())
    monkeypatch.setattr(invoice_matching.qbo_service, "record_stripe_fee_expense", lambda *a, **k: "JE-1")

    r = client.post("/webhook/stripe", content=b"{}", headers={"stripe-signature": "test"})
    assert r.status_code == 200

    recs = db_session.query(StripeQBORecord).all()
    assert len(recs) == 1
    rec = recs[0]
    assert rec.status == "matched"
    assert rec.qbo_id == "PAY-1"
    assert rec.amount == 10.0


def test_webhook_payout_summary_reconciliation(db_session, monkeypatch):
    app = create_test_app(db_session)
    client = TestClient(app)

    org = Organization(name="Org2", sync_mode=Organization.SyncMode.SUMMARY_PAYOUT)
    db_session.add(org)
    db_session.commit()
    db_session.refresh(org)

    def fake_enqueue_payout(oid, obj):
        invoice_matching.process_payout(db_session, db_session.get(Organization, oid), obj)
        return types.SimpleNamespace(id="job")

    monkeypatch.setattr("app.routers.stripe_webhook.enqueue_payout", fake_enqueue_payout)

    def fake_construct_event(payload, sig, secret):
        return {
            "type": "payout.paid",
            "data": {"object": {"id": "po_1", "amount": 8500, "currency": "usd", "arrival_date": 1700000000}},
        }

    monkeypatch.setattr("stripe.Webhook.construct_event", lambda payload, sig, secret: fake_construct_event(payload, sig, secret))

    monkeypatch.setattr(invoice_matching.qbo_service, "get_qbo_client", lambda *_: object())
    monkeypatch.setattr(invoice_matching.qbo_service, "find_potential_payout_duplicates", lambda *a, **k: [])

    def fake_reconcile(_db, _org, payout_id):
        return {"stripe": {"gross_sales": 100, "fees": 5, "refunds": 10, "net": 85, "fx_diff": 2}}

    monkeypatch.setattr(invoice_matching.reporting_service, "reconcile_payout", fake_reconcile)
    monkeypatch.setattr(invoice_matching.qbo_service, "record_payout_summary_journal", lambda *a, **k: "JE-123")
    monkeypatch.setattr(invoice_matching.qbo_service, "persist_tokens_if_changed", lambda *a, **k: None)

    r = client.post("/webhook/stripe", content=b"{}", headers={"stripe-signature": "test"})
    assert r.status_code == 200

    rec = db_session.query(StripeQBORecord).one()
    assert rec.status == "summarized"
    assert rec.qbo_id == "JE-123"


def test_webhook_charge_unmatched_creates_exception(db_session, monkeypatch):
    app = create_test_app(db_session)
    client = TestClient(app)

    org = Organization(name="Org3")
    db_session.add(org)
    db_session.commit()

    def fake_enqueue_charge(oid, obj):
        invoice_matching.process_charge(db_session, db_session.get(Organization, oid), obj)
        return types.SimpleNamespace(id="job")

    monkeypatch.setattr("app.routers.stripe_webhook.enqueue_charge", fake_enqueue_charge)

    def fake_construct_event(payload, sig, secret):
        return {
            "type": "charge.succeeded",
            "data": {"object": {"id": "ch_ex_1", "amount": 700, "currency": "usd", "customer": "cus_1"}},
        }

    monkeypatch.setattr("stripe.Webhook.construct_event", lambda payload, sig, secret: fake_construct_event(payload, sig, secret))

    monkeypatch.setattr(invoice_matching.qbo_service, "get_qbo_client", lambda *_: object())
    monkeypatch.setattr(invoice_matching.qbo_service, "find_invoice_by_number", lambda *a, **k: None)
    monkeypatch.setattr(invoice_matching.qbo_service, "find_open_invoice", lambda *a, **k: None)
    monkeypatch.setattr(invoice_matching.qbo_service, "get_or_create_customer", lambda *a, **k: {"value": "C"})
    monkeypatch.setattr(invoice_matching.qbo_service, "create_sales_receipt", lambda *a, **k: "SR-1")
    monkeypatch.setattr(invoice_matching.qbo_service, "persist_tokens_if_changed", lambda *a, **k: None)
    monkeypatch.setattr(invoice_matching.stripe_service, "get_customer", lambda cid: {"name": "A B", "email": "a@b.com"})

    r = client.post("/webhook/stripe", content=b"{}", headers={"stripe-signature": "test"})
    assert r.status_code == 200

    rec = db_session.query(StripeQBORecord).one()
    assert rec.status == "new_receipt"
    ex = db_session.query(SyncException).one()
    assert ex.type == SyncExceptionType.UNMATCHED_INVOICE


def test_multi_org_isolation_by_stripe_account(db_session, monkeypatch):
    app = create_test_app(db_session)
    client = TestClient(app)

    org1 = Organization(name="OrgA")
    org2 = Organization(name="OrgB")
    db_session.add_all([org1, org2])
    db_session.commit()
    db_session.refresh(org1)
    db_session.refresh(org2)

    sa1 = StripeAccount(org_id=org1.id, stripe_account_id="acct_A", connected=True)
    sa2 = StripeAccount(org_id=org2.id, stripe_account_id="acct_B", connected=True)
    db_session.add_all([sa1, sa2])
    db_session.commit()

    def fake_enqueue_charge(oid, obj):
        invoice_matching.process_charge(db_session, db_session.get(Organization, oid), obj)
        return types.SimpleNamespace(id="job")

    monkeypatch.setattr("app.routers.stripe_webhook.enqueue_charge", fake_enqueue_charge)

    def mk_event(ch_id):
        return {"type": "charge.succeeded", "data": {"object": {"id": ch_id, "amount": 500, "currency": "usd"}}}

    def construct_for_payload(payload, sig, secret):
        return mk_event("ch_A") if payload == b"A" else mk_event("ch_B")

    monkeypatch.setattr("stripe.Webhook.construct_event", construct_for_payload)

    monkeypatch.setattr(invoice_matching.qbo_service, "get_qbo_client", lambda *_: object())
    monkeypatch.setattr(invoice_matching.qbo_service, "find_invoice_by_number", lambda *a, **k: None)
    monkeypatch.setattr(invoice_matching.qbo_service, "find_open_invoice", lambda *a, **k: None)
    monkeypatch.setattr(invoice_matching.qbo_service, "get_or_create_customer", lambda *a, **k: {"value": "C"})
    monkeypatch.setattr(invoice_matching.qbo_service, "create_sales_receipt", lambda *a, **k: "SR-X")
    monkeypatch.setattr(invoice_matching.qbo_service, "persist_tokens_if_changed", lambda *a, **k: None)

    r1 = client.post("/webhook/stripe", content=b"A", headers={"stripe-signature": "t", "Stripe-Account": "acct_A"})
    assert r1.status_code == 200
    r2 = client.post("/webhook/stripe", content=b"B", headers={"stripe-signature": "t", "Stripe-Account": "acct_B"})
    assert r2.status_code == 200

    recs = db_session.query(StripeQBORecord).all()
    assert len(recs) == 2
    org_ids = {r.org_id for r in recs}
    assert org1.id in org_ids and org2.id in org_ids
