from decimal import Decimal
from datetime import datetime, timezone
import re
import structlog
from sqlalchemy.orm import Session
from ..models import StripeQBORecord, SyncException, SyncExceptionType, Organization
from ..database import SessionLocal
from . import stripe_service, qbo_service
from . import reporting_service

logger = structlog.get_logger(__name__)

def extract_invoice_reference(obj: dict) -> str | None:
    metadata = (obj.get("metadata") or {}) or {}
    inv_ref = (
        metadata.get("qbo_invoice")
        or metadata.get("invoice")
        or metadata.get("invoice_number")
        or metadata.get("invoice_id")
    )
    if inv_ref:
        return inv_ref
    desc = obj.get("description")
    if desc:
        m = re.search(r"(INV[- ]?\d+|Invoice[- ]?\d+)", desc, flags=re.IGNORECASE)
        if m:
            token = re.sub(r"[^0-9]", "", m.group(0))
            if token:
                return token
    return None


def extract_charge_data(obj: dict) -> tuple[dict, str, Decimal, str, Decimal]:
    is_pi = obj.get("object") == "payment_intent"
    charge = obj
    if is_pi:
        charges = ((obj.get("charges") or {}).get("data") or [])
        if charges:
            charge = charges[0]
    stripe_id = charge.get("id") or obj.get("id")
    amount_cents = charge.get("amount") or charge.get("amount_received") or obj.get("amount")
    gross = Decimal(amount_cents or 0) / 100
    currency = (charge.get("currency") or obj.get("currency") or "usd").lower()
    fee = Decimal("0")
    bt_id = charge.get("balance_transaction")
    if not bt_id and is_pi and ((obj.get("charges") or {}).get("data") or []):
        bt_id = ((obj.get("charges") or {}).get("data") or [])[0].get("balance_transaction")
    if bt_id:
        bt = stripe_service.get_balance_transaction(bt_id)
        if bt:
            fee = Decimal(bt.fee) / 100
    return charge, stripe_id, gross, currency, fee


def get_customer_info(charge: dict, obj: dict) -> tuple[str | None, str | None]:
    customer_name = None
    customer_email = None
    cust_id = charge.get("customer") or obj.get("customer")
    if cust_id:
        customer = stripe_service.get_customer(cust_id)
        if customer:
            customer_name = customer.get("name")
            customer_email = customer.get("email")
    return customer_name, customer_email


def post_fee_if_any(db: Session, org: Organization, qbo_client, fee: Decimal, currency: str, stripe_id: str):
    if fee > 0:
        qbo_service.record_stripe_fee_expense(qbo_client, org, fee, currency, memo=f"Stripe fee {stripe_id}")
        qbo_service.persist_tokens_if_changed(db, org, qbo_client)


def record_payment(db: Session, org: Organization, qbo_client, invoice, amount: Decimal, currency: str, memo: str) -> str:
    pay_id = qbo_service.record_invoice_payment(qbo_client, org, invoice, amount, currency, memo=memo)
    qbo_service.persist_tokens_if_changed(db, org, qbo_client)
    return pay_id


def create_sales_receipt_flow(db: Session, org: Organization, qbo_client, customer_name: str | None, customer_email: str | None, amount: Decimal, currency: str, memo: str) -> tuple[str, bool]:
    cust_ref = qbo_service.get_or_create_customer(qbo_client, customer_name, customer_email)
    sr_id = qbo_service.create_sales_receipt(qbo_client, org, cust_ref, amount, "Stripe sale", currency, memo=memo)
    qbo_service.persist_tokens_if_changed(db, org, qbo_client)
    return sr_id, True

def process_charge(db: Session, org, obj: dict):
    charge, stripe_id, gross, currency, fee = extract_charge_data(obj)
    logger.info("charge.process.start", org_id=getattr(org, "id", None), stripe_id=stripe_id, amount=float(gross), currency=currency)
    if db.query(StripeQBORecord).filter_by(stripe_id=stripe_id).first():
        logger.info("charge.skip.duplicate", stripe_id=stripe_id)
        return
    qbo_client = qbo_service.get_qbo_client(org.qbo_account)
    inv_ref = extract_invoice_reference(charge) or extract_invoice_reference(obj)
    qbo_invoice = qbo_service.find_invoice_by_number(qbo_client, inv_ref) if inv_ref else None

    status = "new_receipt"
    needs_review = False
    qbo_entity_id = None

    is_summary = getattr(org, "is_summary_mode", None) and org.is_summary_mode
    if is_summary:
        logger.info("charge.staged.summary_mode", stripe_id=stripe_id)
        status = "staged"
    else:
        if qbo_invoice:
            pay_id = record_payment(db, org, qbo_client, qbo_invoice, gross, currency, memo=f"Stripe {stripe_id}")
            status = "matched"
            qbo_entity_id = pay_id
            logger.info("charge.matched.invoice", stripe_id=stripe_id, invoice_ref=inv_ref, qbo_payment_id=pay_id)
        else:
            customer_name, customer_email = get_customer_info(charge, obj)
            if customer_email:
                alt_inv = qbo_service.find_open_invoice(qbo_client, customer_email, gross, currency)
                if alt_inv:
                    pay_id = record_payment(db, org, qbo_client, alt_inv, gross, currency, memo=f"Stripe {stripe_id}")
                    status = "matched"
                    qbo_entity_id = pay_id
                    logger.info("charge.matched.open_invoice", stripe_id=stripe_id, customer_email=customer_email, qbo_payment_id=pay_id)
                else:
                    sr_id, needs_review = create_sales_receipt_flow(db, org, qbo_client, customer_name, customer_email, gross, currency, memo=f"Stripe {stripe_id}")
                    status = "new_receipt"
                    qbo_entity_id = sr_id
                    logger.info("charge.sales_receipt.created", stripe_id=stripe_id, qbo_sales_receipt_id=sr_id, needs_review=needs_review)
            else:
                sr_id, needs_review = create_sales_receipt_flow(db, org, qbo_client, None, None, gross, currency, memo=f"Stripe {stripe_id}")
                status = "new_receipt"
                qbo_entity_id = sr_id
                logger.info("charge.sales_receipt.created", stripe_id=stripe_id, qbo_sales_receipt_id=sr_id, needs_review=needs_review)

        post_fee_if_any(db, org, qbo_client, fee, currency, stripe_id)
        if fee and fee > 0:
            logger.info("charge.fee.recorded", stripe_id=stripe_id, fee=float(fee))

    rec = StripeQBORecord(
        org_id=org.id,
        stripe_id=stripe_id,
        qbo_id=qbo_entity_id,
        type="charge",
        status=status,
        needs_review=needs_review,
        amount=float(gross),
        currency=currency,
    )
    db.add(rec)
    if needs_review:
        db.add(SyncException(
            org_id=org.id,
            stripe_object_id=stripe_id,
            type=SyncExceptionType.UNMATCHED_INVOICE,
            message="No matching invoice found",
        ))
        logger.info("charge.exception.unmatched_invoice", stripe_id=stripe_id)
    db.commit()
    logger.info("charge.process.end", stripe_id=stripe_id, status=status, qbo_entity_id=qbo_entity_id)


def process_refund(db: Session, org, refund: dict):
    stripe_id = refund["id"]
    logger.info("refund.process.start", org_id=getattr(org, "id", None), stripe_id=stripe_id)
    if db.query(StripeQBORecord).filter_by(stripe_id=stripe_id).first():
        logger.info("refund.skip.duplicate", stripe_id=stripe_id)
        return

    amount_cents = refund.get("amount")
    amount = Decimal(amount_cents or 0) / 100
    currency = (refund.get("currency") or "usd").lower()

    is_summary = getattr(org, "sync_mode", None) and getattr(getattr(org, "sync_mode"), "name", str(org.sync_mode)) == "SUMMARY_PAYOUT"
    if is_summary:
        qbo_entity = None
        status = "staged_refund"
        logger.info("refund.staged.summary_mode", stripe_id=stripe_id)
    else:
        qbo_client = qbo_service.get_qbo_client(org.qbo_account)
        qbo_entity = qbo_service.record_stripe_refund_expense(qbo_client, org, amount, currency, memo=f"Stripe refund {stripe_id}")
        qbo_service.persist_tokens_if_changed(db, org, qbo_client)
        status = "refunded"
        logger.info("refund.recorded", stripe_id=stripe_id, qbo_entity_id=qbo_entity)

    rec = StripeQBORecord(
        org_id=org.id,
        stripe_id=stripe_id,
        qbo_id=qbo_entity,
        type="refund",
        status=status,
        needs_review=False,
        amount=float(amount),
        currency=currency,
    )
    db.add(rec)
    db.commit()
    logger.info("refund.process.end", stripe_id=stripe_id, status=status, qbo_entity_id=qbo_entity)


def process_charge_bg(org_id: int, obj: dict):
    db: Session = SessionLocal()
    try:
        org = db.get(Organization, org_id)
        if not org:
            return
        process_charge(db, org, obj)
    finally:
        db.close()


def process_refund_bg(org_id: int, refund: dict):
    db: Session = SessionLocal()
    try:
        org = db.get(Organization, org_id)
        if not org:
            return
        process_refund(db, org, refund)
    finally:
        db.close()


def process_payout_bg(org_id: int, payout: dict):
    db: Session = SessionLocal()
    try:
        org = db.get(Organization, org_id)
        if not org:
            return
        process_payout(db, org, payout)
    finally:
        db.close()


def process_payout(db: Session, org, payout: dict):
    stripe_id = payout["id"]
    logger.info("payout.process.start", org_id=getattr(org, "id", None), stripe_id=stripe_id)
    if db.query(StripeQBORecord).filter_by(stripe_id=stripe_id).first():
        logger.info("payout.skip.duplicate", stripe_id=stripe_id)
        return

    amount_cents = payout.get("amount")
    amount = Decimal(amount_cents or 0) / 100
    currency = (payout.get("currency") or "usd").lower()
    # Prefer arrival_date; fallback to created
    ts = payout.get("arrival_date") or payout.get("created")
    txn_date = None
    if ts:
        try:
            txn_date = datetime.fromtimestamp(int(ts), timezone.utc).date().isoformat()
        except Exception:
            txn_date = None

    qbo_client = qbo_service.get_qbo_client(org.qbo_account)
    is_summary = getattr(org, "sync_mode", None) and getattr(getattr(org, "sync_mode"), "name", str(org.sync_mode)) == "SUMMARY_PAYOUT"

    # Bank-feed duplicate prevention for payouts: look for existing Deposit/Transfer near date
    dupes = []
    if getattr(org, "dedupe_enabled", True):
        day_window = getattr(org, "dedupe_day_window", 3) or 3
        tol = getattr(org, "dedupe_amount_tolerance", 0.5)
        try:
            tol_dec = Decimal(str(tol))
        except Exception:
            tol_dec = Decimal("0.50")
        dupes = qbo_service.find_potential_payout_duplicates(qbo_client, amount, txn_date, day_window=day_window, amount_tolerance=tol_dec)
    if dupes:
        logger.info("payout.duplicate.skipped", stripe_id=stripe_id, dupes=dupes)
        db.add(SyncException(
            org_id=org.id,
            stripe_object_id=stripe_id,
            type=SyncExceptionType.DUPLICATE_PAYMENT,
            message=f"Potential duplicate in QBO for payout {stripe_id}: {dupes}",
        ))
        rec = StripeQBORecord(
            org_id=org.id,
            stripe_id=stripe_id,
            qbo_id=None,
            type="payout",
            status="duplicate_skipped",
            needs_review=True,
            amount=float(amount),
            currency=currency,
        )
        db.add(rec)
        db.commit()
        logger.info("payout.process.end", stripe_id=stripe_id, status="duplicate_skipped")
        return
    if is_summary:
        # Use reporting_service to compute totals for this payout
        rep = reporting_service.reconcile_payout(db, org, stripe_id)
        st = rep.get("stripe", {})
        gross_sales = Decimal(str(st.get("gross_sales", 0)))
        fees = Decimal(str(st.get("fees", 0)))
        refunds = Decimal(str(st.get("refunds", 0)))
        net = Decimal(str(st.get("net", 0)))
        fx_diff = Decimal(str(st.get("fx_diff", 0)))
        je_id = qbo_service.record_payout_summary_journal(qbo_client, org, gross_sales, fees, refunds, net, currency, memo=f"Stripe payout {stripe_id}", fx_diff=fx_diff, txn_date=txn_date)
        qbo_service.persist_tokens_if_changed(db, org, qbo_client)
        qbo_entity_id = je_id
        status = "summarized"
        logger.info("payout.summarized", stripe_id=stripe_id, qbo_journal_id=je_id, fx_diff=float(fx_diff))
    else:
        # Record transfer from clearing to bank
        transfer_id = qbo_service.record_transfer(qbo_client, org, amount, currency, memo=f"Stripe payout {stripe_id}", txn_date=txn_date)
        qbo_service.persist_tokens_if_changed(db, org, qbo_client)
        qbo_entity_id = transfer_id
        status = "transferred"
        logger.info("payout.transferred", stripe_id=stripe_id, qbo_transfer_id=transfer_id)

    rec = StripeQBORecord(
        org_id=org.id,
        stripe_id=stripe_id,
        qbo_id=qbo_entity_id,
        type="payout",
        status=status,
        needs_review=False,
        amount=float(amount),
        currency=currency,
    )
    db.add(rec)
    db.commit()
