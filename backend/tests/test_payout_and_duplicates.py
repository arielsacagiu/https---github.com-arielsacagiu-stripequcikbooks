from decimal import Decimal

from app.services import invoice_matching
from app.services import qbo_service

from app.models import StripeQBORecord, SyncException, SyncExceptionType, Organization


def _reset_tables(db):
    db.query(StripeQBORecord).delete()
    db.query(SyncException).delete()
    db.commit()


def test_payout_duplicate_skipped_records_exception_and_rec(db_session, org, monkeypatch):
    _reset_tables(db_session)

    class DummyQB:
        pass

    # Return a dummy client
    monkeypatch.setattr(invoice_matching.qbo_service, "get_qbo_client", lambda *_: DummyQB())

    # Force duplicates found
    monkeypatch.setattr(
        invoice_matching.qbo_service,
        "find_potential_payout_duplicates",
        lambda qb, amount, txn_date, day_window=3, amount_tolerance=Decimal("0.50"): [
            {"type": "Deposit", "id": "D1", "date": txn_date}
        ],
    )

    # Make sure no posting is attempted
    monkeypatch.setattr(invoice_matching.qbo_service, "record_transfer", lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not be called")))
    monkeypatch.setattr(invoice_matching.qbo_service, "record_payout_summary_journal", lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not be called")))

    payout = {"id": "po_dup_1", "amount": 1000, "currency": "usd", "arrival_date": 1700000000}
    invoice_matching.process_payout(db_session, org, payout)

    rec = db_session.query(StripeQBORecord).one()
    assert rec.status == "duplicate_skipped"
    assert rec.needs_review is True

    ex = db_session.query(SyncException).one()
    assert ex.type == SyncExceptionType.DUPLICATE_PAYMENT


def test_payout_transfer_when_no_duplicates_transaction_mode(db_session, org, monkeypatch):
    _reset_tables(db_session)

    class DummyQB:
        pass

    monkeypatch.setattr(invoice_matching.qbo_service, "get_qbo_client", lambda *_: DummyQB())
    monkeypatch.setattr(invoice_matching.qbo_service, "find_potential_payout_duplicates", lambda *a, **k: [])

    called = {"args": None, "kwargs": None}

    def fake_record_transfer(qb, _org, amount, currency, memo=None, txn_date=None):
        called["args"] = (amount, currency)
        called["kwargs"] = {"memo": memo, "txn_date": txn_date}
        assert isinstance(amount, Decimal)
        assert currency == "usd"
        assert memo and "Stripe payout" in memo
        assert txn_date is None or isinstance(txn_date, str)
        return "TR-1"

    monkeypatch.setattr(invoice_matching.qbo_service, "record_transfer", fake_record_transfer)

    payout = {"id": "po_tr_1", "amount": 2500, "currency": "usd", "arrival_date": 1700000000}
    invoice_matching.process_payout(db_session, org, payout)

    rec = db_session.query(StripeQBORecord).one()
    assert rec.status == "transferred"
    assert rec.qbo_id == "TR-1"
    assert called["args"][0] == Decimal("25")


def test_payout_summary_mode_posts_summary_journal(db_session, org, monkeypatch):
    _reset_tables(db_session)
    org.sync_mode = Organization.SyncMode.SUMMARY_PAYOUT

    class DummyQB:
        pass

    monkeypatch.setattr(invoice_matching.qbo_service, "get_qbo_client", lambda *_: DummyQB())
    monkeypatch.setattr(invoice_matching.qbo_service, "find_potential_payout_duplicates", lambda *a, **k: [])

    # Provide deterministic reconciliation data
    def fake_reconcile(_db, _org, payout_id):
        return {
            "stripe": {
                "gross_sales": 100,
                "fees": 5,
                "refunds": 10,
                "net": 85,
                "fx_diff": 2,
            }
        }

    monkeypatch.setattr(invoice_matching.reporting_service, "reconcile_payout", fake_reconcile)

    observed = {}

    def fake_summary_journal(qb, _org, gross_sales, fees, refunds, net, currency=None, memo=None, fx_diff=Decimal("0"), txn_date=None):
        observed.update(
            gross_sales=gross_sales,
            fees=fees,
            refunds=refunds,
            net=net,
            fx_diff=fx_diff,
            currency=currency,
            memo=memo,
            txn_date=txn_date,
        )
        return "JE-123"

    monkeypatch.setattr(invoice_matching.qbo_service, "record_payout_summary_journal", fake_summary_journal)

    payout = {"id": "po_sum_1", "amount": 8500, "currency": "usd", "arrival_date": 1700000000}
    invoice_matching.process_payout(db_session, org, payout)

    rec = db_session.query(StripeQBORecord).one()
    assert rec.status == "summarized"
    assert rec.qbo_id == "JE-123"

    assert observed["gross_sales"] == Decimal("100")
    assert observed["fees"] == Decimal("5")
    assert observed["refunds"] == Decimal("10")
    assert observed["net"] == Decimal("85")
    assert observed["fx_diff"] == Decimal("2")
    assert observed["currency"] == "usd"
    assert "Stripe payout" in observed["memo"]


def test_find_potential_payout_duplicates_query_contains_filters(monkeypatch):
    class DummyQB:
        def __init__(self):
            self.queries = []
        def query(self, q):
            self.queries.append(q)
            return []

    qb = DummyQB()
    res = qbo_service.find_potential_payout_duplicates(
        qb,
        amount=Decimal("100"),
        txn_date="2025-11-10",
        day_window=2,
        amount_tolerance=Decimal("0.25"),
    )
    assert res == []
    assert len(qb.queries) == 2

    dep_q = qb.queries[0]
    tr_q = qb.queries[1]

    assert ">= 99.75" in dep_q and "<= 100.25" in dep_q
    assert "TxnDate >= '2025-11-08'" in dep_q and "TxnDate <= '2025-11-12'" in dep_q

    assert "Amount >= 99.75" in tr_q and "Amount <= 100.25" in tr_q
    assert "TxnDate >= '2025-11-08'" in tr_q and "TxnDate <= '2025-11-12'" in tr_q
