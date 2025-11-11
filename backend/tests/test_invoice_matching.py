import types
from decimal import Decimal

from app.services import invoice_matching
from app.models import StripeQBORecord, SyncException, Organization


def _reset_tables(db):
    db.query(StripeQBORecord).delete()
    db.query(SyncException).delete()
    db.commit()


def test_extract_invoice_reference_metadata_and_description():
    # Metadata wins
    obj = {"metadata": {"qbo_invoice": "12345"}}
    assert invoice_matching.extract_invoice_reference(obj) == "12345"
    # Description fallback with INV token
    obj2 = {"description": "Payment for INV-98765"}
    assert invoice_matching.extract_invoice_reference(obj2) == "98765"
    # None case
    assert invoice_matching.extract_invoice_reference({}) is None


def test_process_charge_invoice_match(db_session, org, monkeypatch):
    _reset_tables(db_session)

    calls = {"payment": 0, "fee": 0, "persist": 0}

    def fake_get_qbo_client(_):
        return object()

    class DummyInv:
        Id = "INV1"
        CustomerRef = {"value": "C1"}

    def fake_find_invoice_by_number(qb, inv):
        return DummyInv()

    def fake_record_invoice_payment(qb, _org, inv, amount, currency, memo=None):
        calls["payment"] += 1
        # Validate amount pass-through
        assert Decimal(str(amount)) == Decimal("10")
        assert currency == "usd"
        return "PAY-1"

    def fake_persist(db, _org, qb):
        calls["persist"] += 1

    class DummyBT:
        fee = 200  # $2.00

    def fake_get_balance_transaction(_):
        return DummyBT()

    def fake_record_stripe_fee_expense(qb, _org, fee, cur, memo=None):
        calls["fee"] += 1
        assert Decimal(str(fee)) == Decimal("2")
        return "JE-1"

    monkeypatch.setattr(invoice_matching.qbo_service, "get_qbo_client", fake_get_qbo_client)
    monkeypatch.setattr(invoice_matching.qbo_service, "find_invoice_by_number", fake_find_invoice_by_number)
    monkeypatch.setattr(invoice_matching.qbo_service, "record_invoice_payment", fake_record_invoice_payment)
    monkeypatch.setattr(invoice_matching.qbo_service, "persist_tokens_if_changed", fake_persist)
    monkeypatch.setattr(invoice_matching.stripe_service, "get_balance_transaction", fake_get_balance_transaction)
    monkeypatch.setattr(invoice_matching.qbo_service, "record_stripe_fee_expense", fake_record_stripe_fee_expense)

    obj = {"id": "ch_1", "amount": 1000, "currency": "usd", "metadata": {"qbo_invoice": "ANY"}, "balance_transaction": "bt_1"}
    invoice_matching.process_charge(db_session, org, obj)

    recs = db_session.query(StripeQBORecord).all()
    assert len(recs) == 1
    assert recs[0].status == "matched"
    assert recs[0].type == "charge"
    assert calls["payment"] == 1
    assert calls["fee"] == 1


def test_process_charge_open_invoice_fallback(db_session, org, monkeypatch):
    _reset_tables(db_session)

    def fake_get_qbo_client(_):
        return object()

    def fake_find_invoice_by_number(qb, inv):
        return None

    class DummyInv:
        Id = "INV2"
        CustomerRef = {"value": "C2"}

    def fake_find_open_invoice(qb, email, amount, currency):
        assert email == "a@b.com"
        return DummyInv()

    def fake_record_invoice_payment(qb, _org, inv, amount, currency, memo=None):
        return "PAY-2"

    def fake_get_customer(_cid):
        return {"name": "A B", "email": "a@b.com"}

    monkeypatch.setattr(invoice_matching.qbo_service, "get_qbo_client", fake_get_qbo_client)
    monkeypatch.setattr(invoice_matching.qbo_service, "find_invoice_by_number", fake_find_invoice_by_number)
    monkeypatch.setattr(invoice_matching.qbo_service, "find_open_invoice", fake_find_open_invoice)
    monkeypatch.setattr(invoice_matching.qbo_service, "record_invoice_payment", fake_record_invoice_payment)
    monkeypatch.setattr(invoice_matching.stripe_service, "get_customer", lambda cid: fake_get_customer(cid))

    obj = {"id": "ch_2", "amount": 500, "currency": "usd", "customer": "cus_1"}
    invoice_matching.process_charge(db_session, org, obj)

    rec = db_session.query(StripeQBORecord).one()
    assert rec.status == "matched"
    assert rec.qbo_id == "PAY-2"


def test_process_charge_sales_receipt_fallback(db_session, org, monkeypatch):
    _reset_tables(db_session)

    def fake_get_qbo_client(_):
        return object()

    def fake_find_invoice_by_number(qb, inv):
        return None

    def fake_find_open_invoice(qb, email, amount, currency):
        return None

    def fake_get_customer(_cid):
        return {"name": "A B", "email": "a@b.com"}

    def fake_get_or_create_customer(qb, name, email):
        return {"value": "CUST"}

    def fake_create_sales_receipt(qb, _org, cust_ref, amount, desc, currency, memo=None):
        return "SR-1"

    monkeypatch.setattr(invoice_matching.qbo_service, "get_qbo_client", fake_get_qbo_client)
    monkeypatch.setattr(invoice_matching.qbo_service, "find_invoice_by_number", fake_find_invoice_by_number)
    monkeypatch.setattr(invoice_matching.qbo_service, "find_open_invoice", fake_find_open_invoice)
    monkeypatch.setattr(invoice_matching.qbo_service, "get_or_create_customer", fake_get_or_create_customer)
    monkeypatch.setattr(invoice_matching.qbo_service, "create_sales_receipt", fake_create_sales_receipt)
    monkeypatch.setattr(invoice_matching.stripe_service, "get_customer", lambda cid: fake_get_customer(cid))

    obj = {"id": "ch_3", "amount": 700, "currency": "usd", "customer": "cus_1"}
    invoice_matching.process_charge(db_session, org, obj)

    rec = db_session.query(StripeQBORecord).one()
    assert rec.status == "new_receipt"
    assert rec.qbo_id == "SR-1"

    ex = db_session.query(SyncException).one()
    assert ex.type.name == "UNMATCHED_INVOICE"


def test_process_charge_summary_mode_stages_only(db_session, org, monkeypatch):
    _reset_tables(db_session)
    org.sync_mode = Organization.SyncMode.SUMMARY_PAYOUT

    counts = {"posted": 0}

    def fake_get_qbo_client(_):
        return object()

    def bump(*args, **kwargs):
        counts["posted"] += 1

    # Ensure no posting functions get called
    monkeypatch.setattr(invoice_matching.qbo_service, "get_qbo_client", fake_get_qbo_client)
    monkeypatch.setattr(invoice_matching.qbo_service, "record_invoice_payment", lambda *a, **k: bump())
    monkeypatch.setattr(invoice_matching.qbo_service, "create_sales_receipt", lambda *a, **k: bump())
    monkeypatch.setattr(invoice_matching.qbo_service, "record_stripe_fee_expense", lambda *a, **k: bump())

    obj = {"id": "ch_4", "amount": 1200, "currency": "usd"}
    invoice_matching.process_charge(db_session, org, obj)

    rec = db_session.query(StripeQBORecord).one()
    assert rec.status == "staged"
    assert counts["posted"] == 0


def test_process_charge_payment_intent_path(db_session, org, monkeypatch):
    _reset_tables(db_session)

    def fake_get_qbo_client(_):
        return object()

    monkeypatch.setattr(invoice_matching.qbo_service, "get_qbo_client", fake_get_qbo_client)
    monkeypatch.setattr(invoice_matching.qbo_service, "find_invoice_by_number", lambda *a, **k: None)
    monkeypatch.setattr(invoice_matching.qbo_service, "find_open_invoice", lambda *a, **k: None)
    monkeypatch.setattr(invoice_matching.qbo_service, "get_or_create_customer", lambda *a, **k: {"value": "C"})
    monkeypatch.setattr(invoice_matching.qbo_service, "create_sales_receipt", lambda *a, **k: "SR-PI")

    obj = {
        "object": "payment_intent",
        "id": "pi_1",
        "charges": {
            "data": [
                {
                    "id": "ch_pi1",
                    "amount": 900,
                    "currency": "usd",
                    "balance_transaction": "bt_pi1",
                }
            ]
        },
    }
    invoice_matching.process_charge(db_session, org, obj)
    rec = db_session.query(StripeQBORecord).one()
    assert rec.stripe_id == "ch_pi1"
    assert rec.qbo_id == "SR-PI"


def test_process_charge_duplicate_skips(db_session, org, monkeypatch):
    _reset_tables(db_session)

    # seed a record first
    db_session.add(StripeQBORecord(org_id=org.id, stripe_id="ch_dup", qbo_id=None, type="charge", status="matched", needs_review=False, amount=10.0, currency="usd"))
    db_session.commit()

    def fake_get_qbo_client(_):
        return object()

    monkeypatch.setattr(invoice_matching.qbo_service, "get_qbo_client", fake_get_qbo_client)

    obj = {"id": "ch_dup", "amount": 1000, "currency": "usd"}
    invoice_matching.process_charge(db_session, org, obj)

    # still 1 record
    recs = db_session.query(StripeQBORecord).filter_by(stripe_id="ch_dup").all()
    assert len(recs) == 1
