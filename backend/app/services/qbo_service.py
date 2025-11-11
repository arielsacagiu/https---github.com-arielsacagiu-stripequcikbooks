from __future__ import annotations
from typing import Optional
from decimal import Decimal

from intuitlib.client import AuthClient
try:
    from quickbooks import QuickBooks  # type: ignore
    from quickbooks.objects.customer import Customer  # type: ignore
    from quickbooks.objects.invoice import Invoice  # type: ignore
    from quickbooks.objects.payment import Payment  # type: ignore
    from quickbooks.objects.salesreceipt import SalesReceipt  # type: ignore
    from quickbooks.objects.account import Account  # type: ignore
    from quickbooks.objects.journalentry import JournalEntry, JournalEntryLineDetail  # type: ignore
    try:
        from quickbooks.objects.base import Ref, LinkedTxn, Line  # type: ignore
    except Exception:
        from quickbooks.objects.base import Ref, LinkedTxn  # type: ignore
        from quickbooks.objects.detailline import Line  # type: ignore
    from quickbooks.objects.transfer import Transfer  # type: ignore
    from quickbooks.objects.item import Item  # type: ignore
except Exception:
    class QuickBooks:  # type: ignore
        pass
    class _QBBase:
        def save(self, qb=None):
            return None
    class Customer(_QBBase):
        pass
    class Invoice(_QBBase):
        pass
    class Payment(_QBBase):
        pass
    class SalesReceipt(_QBBase):
        pass
    class Account(_QBBase):
        pass
    class JournalEntry(_QBBase):
        pass
    class JournalEntryLineDetail:
        pass
    class Ref:
        def __init__(self, value=None, name=None):
            self.value = value
            self.name = name
    class LinkedTxn:
        def __init__(self, TxnId=None, TxnType=None):
            self.TxnId = TxnId
            self.TxnType = TxnType
    class Line:
        def __init__(self):
            pass
    class Transfer(_QBBase):
        pass
    class Item(_QBBase):
        pass

from ..config import settings
from ..cache import cache
from ..models import QuickBooksAccount, Organization
from sqlalchemy.orm import Session


# ---------- CORE CLIENT ----------

def get_qbo_client(qbo_account: QuickBooksAccount) -> QuickBooks:
    if not qbo_account or not qbo_account.refresh_token or not qbo_account.realm_id:
        raise ValueError("QuickBooks not connected for this org")

    auth_client = AuthClient(
        client_id=settings.QBO_CLIENT_ID,
        client_secret=settings.QBO_CLIENT_SECRET,
        environment=settings.QBO_ENV,
        redirect_uri=settings.QBO_REDIRECT_URI,
    )

    # QuickBooks SDK will use refresh_token internally when saving
    client = QuickBooks(
        auth_client=auth_client,
        refresh_token=qbo_account.refresh_token,
        company_id=qbo_account.realm_id,
    )
    return client


def persist_tokens_if_changed(db: Session, org: Organization, qb: QuickBooks) -> None:
    """
    If the QuickBooks client's auth_client has rotated tokens, persist them to DB.
    Safe no-op if attributes not present.
    """
    try:
        ac = getattr(qb, "auth_client", None)
        if not ac:
            return
        new_access = getattr(ac, "access_token", None)
        new_refresh = getattr(ac, "refresh_token", None)
        qa = org.qbo_account
        changed = False
        if new_access and qa.access_token != new_access:
            qa.access_token = new_access
            changed = True
        if new_refresh and qa.refresh_token != new_refresh:
            qa.refresh_token = new_refresh
            changed = True
        if changed:
            db.add(qa)
            db.commit()
    except Exception:
        # best-effort; ignore persistence issues here
        pass


def _company_id_of(qb) -> str:
    try:
        return getattr(qb, "company_id", None) or getattr(qb, "realm_id", None) or "default"
    except Exception:
        return "default"


def _inv_stub_from(data):
    class _Stub:
        pass
    s = _Stub()
    try:
        setattr(s, "Id", data.get("Id"))
    except Exception:
        pass
    try:
        setattr(s, "CustomerRef", data.get("CustomerRef"))
    except Exception:
        pass
    return s


def _invalidate_invoice_caches(qb, invoice) -> None:
    try:
        cid = _company_id_of(qb)
        docnum = getattr(invoice, "DocNumber", None)
        if docnum:
            cache.delete(f"qbo:invnum:{cid}:{docnum}")
    except Exception:
        pass


# ---------- ACCOUNT HELPERS ----------

def ensure_account(
    qb: QuickBooks,
    name: str,
    acct_type: str,
    acct_subtype: Optional[str] = None,
    currency: Optional[str] = None,
) -> str:
    """
    Ensure an Account exists, return Id.
    acct_type: e.g. 'Bank', 'Expense'
    """
    cid = _company_id_of(qb)
    key = f"qbo:acct:{cid}:{name}:{acct_type}:{acct_subtype or '-'}:{(currency or '').upper() or '-'}"
    cached = cache.get_json(key)
    if isinstance(cached, str) and cached:
        return cached
    query = f"SELECT Id, Name FROM Account WHERE Name = '{name}'"
    res = qb.query(query)
    if res:
        try:
            cache.set_json(key, res[0].Id, settings.QBO_ACCOUNT_MAPPING_TTL)
        except Exception:
            pass
        return res[0].Id

    acct = Account()
    acct.Name = name
    acct.AccountType = acct_type
    if acct_subtype:
        acct.AccountSubType = acct_subtype
    # Best-effort: set currency if provided (requires QBO multi-currency enabled)
    if currency:
        try:
            acct.CurrencyRef = {"value": currency.upper()}
        except Exception:
            # If the SDK/environment doesn't accept CurrencyRef, ignore silently
            pass
    acct.save(qb=qb)
    try:
        cache.set_json(key, acct.Id, settings.QBO_ACCOUNT_MAPPING_TTL)
    except Exception:
        pass
    return acct.Id


def get_clearing_account_id(qb: QuickBooks, org: Organization, currency: Optional[str] = None) -> str:
    # If you later store per-org mapping in DB, read it there.
    # Env default only applies when no currency-specific account is requested.
    if not currency and settings.QBO_CLEARING_ACCT_ID and settings.QBO_CLEARING_ACCT_ID != "0":
        return settings.QBO_CLEARING_ACCT_ID
    acct_name = "Stripe Clearing" if not currency else f"Stripe Clearing - {currency.upper()}"
    return ensure_account(qb, acct_name, "Bank", "CashOnHand", currency)


def get_fee_account_id(qb: QuickBooks, org: Organization) -> str:
    if settings.QBO_FEE_ACCT_ID and settings.QBO_FEE_ACCT_ID != "0":
        return settings.QBO_FEE_ACCT_ID
    return ensure_account(qb, "Stripe Fees", "Expense", "BankCharges")


def get_refund_account_id(qb: QuickBooks, org: Organization) -> str:
    """
    Returns the account to book customer refunds (contra-revenue/expense).
    Creates a default 'Stripe Refunds' expense account if not configured.
    """
    # If you later add a settings.QBO_REFUND_ACCT_ID, prefer it here.
    return ensure_account(qb, "Stripe Refunds", "Expense")


def get_sales_income_account_id(qb: QuickBooks, org: Organization) -> str:
    """
    Ensure a Stripe Sales Income account exists (Income type), return Id.
    """
    return ensure_account(qb, "Stripe Sales Income", "Income", "SalesOfProductIncome")


def ensure_item(qb: QuickBooks, name: str, income_account_id: str) -> str:
    q = f"SELECT Id, Name FROM Item WHERE Name = '{name}'"
    res = qb.query(q)
    if res:
        return res[0].Id
    it = Item()
    it.Name = name
    it.Type = "Service"
    it.IncomeAccountRef = Ref(income_account_id)
    it.Active = True
    it.save(qb=qb)
    return it.Id


def get_fx_gain_account_id(qb: QuickBooks, org: Organization) -> str:
    return ensure_account(qb, "FX Gain", "OtherIncome")


def get_fx_loss_account_id(qb: QuickBooks, org: Organization) -> str:
    return ensure_account(qb, "FX Loss", "OtherExpense")


def get_bank_account_id(qb: QuickBooks, org: Organization, currency: Optional[str] = None) -> str:
    if not currency and settings.QBO_BANK_ACCT_ID and settings.QBO_BANK_ACCT_ID != "0":
        return settings.QBO_BANK_ACCT_ID
    # Prefer a currency-specific settlements account if currency provided
    if currency:
        acct_name = f"Stripe Settlements Bank - {currency.upper()}"
        return ensure_account(qb, acct_name, "Bank", "Checking", currency)
    # Fallback: try to find main Checking
    res = qb.query("SELECT Id, Name FROM Account WHERE AccountType = 'Bank' AND AccountSubType = 'Checking'")
    if res:
        return res[0].Id
    # Or create generic bank
    return ensure_account(qb, "Stripe Settlements Bank", "Bank", "Checking")


# ---------- CUSTOMER HELPERS ----------

def get_or_create_customer(qb: QuickBooks, name: Optional[str], email: Optional[str]) -> Ref:
    if email:
        q = f"SELECT Id, DisplayName FROM Customer WHERE PrimaryEmailAddr.Address = '{email}'"
        res = qb.query(q)
        if res:
            return Ref(res[0].Id, res[0].DisplayName)

    if name:
        q = f"SELECT Id, DisplayName FROM Customer WHERE DisplayName = '{name}'"
        res = qb.query(q)
        if res:
            return Ref(res[0].Id, res[0].DisplayName)

    cust = Customer()
    cust.DisplayName = name or (email or "Stripe Customer")
    if email:
        cust.PrimaryEmailAddr = {"Address": email}
    cust.save(qb=qb)
    return Ref(cust.Id, cust.DisplayName)


# ---------- INVOICE LOOKUPS ----------

def find_invoice_by_number(qb: QuickBooks, number: str) -> Optional[Invoice]:
    cid = _company_id_of(qb)
    key = f"qbo:invnum:{cid}:{number}"
    cached = cache.get_json(key)
    if cached is not None:
        try:
            return _inv_stub_from(cached)
        except Exception:
            return None
    q = f"SELECT * FROM Invoice WHERE DocNumber = '{number}'"
    res = qb.query(q)
    if res:
        inv = res[0]
        try:
            cust_ref = getattr(inv, "CustomerRef", None)
            cust_val = None
            if isinstance(cust_ref, dict):
                cust_val = cust_ref.get("value")
            else:
                cust_val = getattr(cust_ref, "value", None)
            cache.set_json(key, {"Id": getattr(inv, "Id", None), "CustomerRef": {"value": cust_val}}, settings.QBO_INVOICE_BY_NUMBER_TTL)
        except Exception:
            pass
        return inv
    return None


def find_open_invoice(qb: QuickBooks, email: str, amount: Decimal, currency: str) -> Optional[Invoice]:
    cid = _company_id_of(qb)
    key = f"qbo:openinv:{cid}:{email}:{str(amount)}:{currency.lower()}"
    cached = cache.get_json(key)
    if cached is not None:
        try:
            return _inv_stub_from(cached)
        except Exception:
            return None
    # 1. find customer by email
    q_cust = f"SELECT Id FROM Customer WHERE PrimaryEmailAddr.Address = '{email}'"
    cust_res = qb.query(q_cust)
    if not cust_res:
        return None
    cust_id = cust_res[0].Id

    # 2. find open invoices for that customer with same amount
    q_inv = f"SELECT * FROM Invoice WHERE CustomerRef = '{cust_id}' AND Balance > 0"
    invs = qb.query(q_inv)
    for inv in invs:
        # Use TotalAmt or Balance; adjust if partial allowed
        if Decimal(str(inv.TotalAmt)) == amount:
            try:
                cust_ref = getattr(inv, "CustomerRef", None)
                cust_val = None
                if isinstance(cust_ref, dict):
                    cust_val = cust_ref.get("value")
                else:
                    cust_val = getattr(cust_ref, "value", None)
                cache.set_json(key, {"Id": getattr(inv, "Id", None), "CustomerRef": {"value": cust_val}}, settings.QBO_OPEN_INVOICE_TTL)
            except Exception:
                pass
            return inv
    return None


# ---------- PAYMENT / SALES RECEIPT ----------

def record_invoice_payment(
    qb: QuickBooks,
    org: Organization,
    invoice: Invoice,
    amount: Decimal,
    currency: Optional[str] = None,
    memo: Optional[str] = None,
) -> str:
    """
    Create Payment linked to Invoice, deposit to clearing account.
    Returns Payment Id.
    """
    clearing_acct_id = get_clearing_account_id(qb, org, currency)

    p = Payment()
    p.CustomerRef = invoice.CustomerRef
    p.TotalAmt = float(amount)
    if memo:
        try:
            p.PrivateNote = memo
        except Exception:
            pass

    line = Line()
    line.Amount = float(amount)
    line.LinkedTxn = [LinkedTxn(TxnId=invoice.Id, TxnType="Invoice")]
    p.Line = [line]

    p.DepositToAccountRef = Ref(clearing_acct_id)
    # Best-effort: set currency on the Payment when available
    if currency:
        try:
            p.CurrencyRef = {"value": currency.upper()}
        except Exception:
            pass
    p.save(qb=qb)
    try:
        _invalidate_invoice_caches(qb, invoice)
    except Exception:
        pass
    return p.Id


def create_sales_receipt(
    qb: QuickBooks,
    org: Organization,
    customer_ref: Ref,
    amount: Decimal,
    description: str,
    currency: Optional[str] = None,
    memo: Optional[str] = None,
) -> str:
    """
    Create SalesReceipt deposited to clearing account.
    Returns SalesReceipt Id.
    """
    clearing_acct_id = get_clearing_account_id(qb, org, currency)

    sr = SalesReceipt()
    sr.CustomerRef = customer_ref
    sr.DepositToAccountRef = Ref(clearing_acct_id)
    if memo:
        try:
            sr.PrivateNote = memo
        except Exception:
            pass

    line = Line()
    line.Amount = float(amount)
    line.DetailType = "SalesItemLineDetail"
    income_acct_id = get_sales_income_account_id(qb, org)
    fx_gain_acct_id = get_fx_gain_account_id(qb, org)
    fx_loss_acct_id = get_fx_loss_account_id(qb, org)
    item_id = ensure_item(qb, "Stripe Sale", income_acct_id)
    line.SalesItemLineDetail = {
        "Qty": 1,
        "UnitPrice": float(amount),
        "ItemRef": {"value": item_id, "name": description or "Stripe Sale"},
    }
    sr.Line = [line]

    # Best-effort: set currency on the SalesReceipt
    if currency:
        try:
            sr.CurrencyRef = {"value": currency.upper()}
        except Exception:
            pass
    sr.save(qb=qb)
    return sr.Id


# ---------- FEES AS EXPENSE / JOURNAL ----------

def record_stripe_fee_expense(
    qb: QuickBooks,
    org: Organization,
    fee_amount: Decimal,
    currency: Optional[str] = None,
    memo: Optional[str] = None,
) -> str:
    """
    Record Stripe fee as JournalEntry:
      Dr Stripe Fees (expense)
      Cr Stripe Clearing (bank)
    Returns JournalEntry Id.
    """
    if fee_amount <= 0:
        return ""

    clearing_acct_id = get_clearing_account_id(qb, org, currency)
    fee_acct_id = get_fee_account_id(qb, org)

    je = JournalEntry()
    if memo:
        try:
            je.PrivateNote = memo
        except Exception:
            pass
    lines = []

    # Debit fee expense
    l1 = Line()
    l1.Amount = float(fee_amount)
    l1.DetailType = "JournalEntryLineDetail"
    l1.JournalEntryLineDetail = JournalEntryLineDetail()
    l1.JournalEntryLineDetail.PostingType = "Debit"
    l1.JournalEntryLineDetail.AccountRef = Ref(fee_acct_id)
    lines.append(l1)

    # Credit clearing
    l2 = Line()
    l2.Amount = float(fee_amount)
    l2.DetailType = "JournalEntryLineDetail"
    l2.JournalEntryLineDetail = JournalEntryLineDetail()
    l2.JournalEntryLineDetail.PostingType = "Credit"
    l2.JournalEntryLineDetail.AccountRef = Ref(clearing_acct_id)
    lines.append(l2)

    je.Line = lines
    je.save(qb=qb)
    return je.Id


def find_potential_payout_duplicates(
    qb: QuickBooks,
    amount: Decimal,
    txn_date: Optional[str],
    day_window: int = 3,
    amount_tolerance: Decimal = Decimal("0.50"),
) -> list:
    """
    Search for existing Deposits or Transfers in QBO that match the payout net amount
    within a small date window around txn_date. Returns a list of {type, id, date}.
    """
    cid = _company_id_of(qb)
    key = f"qbo:dupes:{cid}:{txn_date or '-'}:{str(amount)}:{day_window}:{str(amount_tolerance)}"
    cached = cache.get_json(key)
    if isinstance(cached, list):
        return cached
    results = []
    try:
        if not txn_date:
            date_filter = ""
        else:
            # Simple date window using SQL BETWEEN
            from datetime import datetime, timedelta
            d = datetime.strptime(txn_date, "%Y-%m-%d").date()
            d0 = (d - timedelta(days=day_window)).isoformat()
            d1 = (d + timedelta(days=day_window)).isoformat()
            date_filter = f" AND TxnDate >= '{d0}' AND TxnDate <= '{d1}'"

        # Range with tolerance to account for pennies/fees rounding
        low = float((amount or Decimal("0")) - (amount_tolerance or Decimal("0")))
        high = float((amount or Decimal("0")) + (amount_tolerance or Decimal("0")))
        # Deposits between low/high
        q_dep = f"SELECT Id, TxnDate, TotalAmt FROM Deposit WHERE TotalAmt >= {low} AND TotalAmt <= {high}{date_filter}"
        dep = qb.query(q_dep) or []
        for r in dep:
            results.append({"type": "Deposit", "id": r.Id, "date": getattr(r, "TxnDate", None)})
        # Transfers between low/high
        q_tr = f"SELECT Id, TxnDate, Amount FROM Transfer WHERE Amount >= {low} AND Amount <= {high}{date_filter}"
        trs = qb.query(q_tr) or []
        for r in trs:
            results.append({"type": "Transfer", "id": r.Id, "date": getattr(r, "TxnDate", None)})
    except Exception:
        # best-effort search only
        pass
    try:
        cache.set_json(key, results, settings.QBO_PAYOUT_DUPES_TTL)
    except Exception:
        pass
    return results


def record_stripe_refund_expense(
    qb: QuickBooks,
    org: Organization,
    refund_amount: Decimal,
    currency: Optional[str] = None,
    memo: Optional[str] = None,
) -> str:
    """
    Record a customer refund as a JournalEntry:
      Dr Stripe Refunds (expense)
      Cr Stripe Clearing (bank)
    Returns JournalEntry Id.
    """
    if refund_amount <= 0:
        return ""

    clearing_acct_id = get_clearing_account_id(qb, org, currency)
    refund_acct_id = get_refund_account_id(qb, org)

    je = JournalEntry()
    if memo:
        try:
            je.PrivateNote = memo
        except Exception:
            pass
    lines = []

    # Debit refunds expense (contra revenue)
    l1 = Line()
    l1.Amount = float(refund_amount)
    l1.DetailType = "JournalEntryLineDetail"
    l1.JournalEntryLineDetail = JournalEntryLineDetail()
    l1.JournalEntryLineDetail.PostingType = "Debit"
    l1.JournalEntryLineDetail.AccountRef = Ref(refund_acct_id)
    lines.append(l1)

    # Credit clearing (funds leave Stripe)
    l2 = Line()
    l2.Amount = float(refund_amount)
    l2.DetailType = "JournalEntryLineDetail"
    l2.JournalEntryLineDetail = JournalEntryLineDetail()
    l2.JournalEntryLineDetail.PostingType = "Credit"
    l2.JournalEntryLineDetail.AccountRef = Ref(clearing_acct_id)
    lines.append(l2)

    je.Line = lines
    je.save(qb=qb)
    return je.Id


# ---------- PAYOUT TRANSFER ----------

def record_transfer(
    qb: QuickBooks,
    org: Organization,
    amount: Decimal,
    currency: Optional[str] = None,
    memo: Optional[str] = None,
    txn_date: Optional[str] = None,
) -> str:
    """
    Transfer from Stripe Clearing to Bank.
    Used for Stripe payouts.
    Returns Transfer Id.
    """
    if amount <= 0:
        return ""

    clearing_acct_id = get_clearing_account_id(qb, org, currency)
    bank_acct_id = get_bank_account_id(qb, org, currency)

    t = Transfer()
    t.Amount = float(amount)
    t.FromAccountRef = Ref(clearing_acct_id)
    t.ToAccountRef = Ref(bank_acct_id)
    if memo:
        try:
            t.PrivateNote = memo
        except Exception:
            pass
    if txn_date:
        try:
            t.TxnDate = txn_date
        except Exception:
            pass
    t.save(qb=qb)
    return t.Id


def record_payout_summary_journal(
    qb: QuickBooks,
    org: Organization,
    gross_sales: Decimal,
    fees: Decimal,
    refunds: Decimal,
    net: Decimal,
    currency: Optional[str] = None,
    memo: Optional[str] = None,
    fx_diff: Decimal = Decimal("0"),
    txn_date: Optional[str] = None,
) -> str:
    """
    Create a JournalEntry summarizing a Stripe payout:
      Dr Bank (net)
      Dr Stripe Fees (fees)
      Dr Stripe Refunds (refunds)
      Cr Stripe Sales Income (gross)
    Returns JournalEntry Id.
    """
    bank_acct_id = get_bank_account_id(qb, org, currency)
    fee_acct_id = get_fee_account_id(qb, org)
    refund_acct_id = get_refund_account_id(qb, org)
    income_acct_id = get_sales_income_account_id(qb, org)
    fx_gain_acct_id = get_fx_gain_account_id(qb, org)
    fx_loss_acct_id = get_fx_loss_account_id(qb, org)

    je = JournalEntry()
    lines = []
    if memo:
        try:
            je.PrivateNote = memo
        except Exception:
            pass
    if txn_date:
        try:
            je.TxnDate = txn_date
        except Exception:
            pass

    # Debit bank with payout amount (net + fx_diff) to match bank feed deposit
    bank_amt = (net or Decimal("0")) + (fx_diff or Decimal("0"))
    if bank_amt and bank_amt > 0:
        l_bank = Line()
        l_bank.Amount = float(bank_amt)
        l_bank.DetailType = "JournalEntryLineDetail"
        l_bank.JournalEntryLineDetail = JournalEntryLineDetail()
        l_bank.JournalEntryLineDetail.PostingType = "Debit"
        l_bank.JournalEntryLineDetail.AccountRef = Ref(bank_acct_id)
        lines.append(l_bank)

    # Debit fees
    if fees and fees > 0:
        l_fee = Line()
        l_fee.Amount = float(fees)
        l_fee.DetailType = "JournalEntryLineDetail"
        l_fee.JournalEntryLineDetail = JournalEntryLineDetail()
        l_fee.JournalEntryLineDetail.PostingType = "Debit"
        l_fee.JournalEntryLineDetail.AccountRef = Ref(fee_acct_id)
        lines.append(l_fee)

    # Debit refunds
    if refunds and refunds > 0:
        l_ref = Line()
        l_ref.Amount = float(refunds)
        l_ref.DetailType = "JournalEntryLineDetail"
        l_ref.JournalEntryLineDetail = JournalEntryLineDetail()
        l_ref.JournalEntryLineDetail.PostingType = "Debit"
        l_ref.JournalEntryLineDetail.AccountRef = Ref(refund_acct_id)
        lines.append(l_ref)

    # Credit income with gross sales
    if gross_sales and gross_sales > 0:
        l_sales = Line()
        l_sales.Amount = float(gross_sales)
        l_sales.DetailType = "JournalEntryLineDetail"
        l_sales.JournalEntryLineDetail = JournalEntryLineDetail()
        l_sales.JournalEntryLineDetail.PostingType = "Credit"
        l_sales.JournalEntryLineDetail.AccountRef = Ref(income_acct_id)
        lines.append(l_sales)

    # FX difference line (if any)
    if fx_diff and fx_diff != 0:
        if fx_diff > 0:
            # Credit FX Gain
            l_fx = Line()
            l_fx.Amount = float(fx_diff)
            l_fx.DetailType = "JournalEntryLineDetail"
            l_fx.JournalEntryLineDetail = JournalEntryLineDetail()
            l_fx.JournalEntryLineDetail.PostingType = "Credit"
            l_fx.JournalEntryLineDetail.AccountRef = Ref(fx_gain_acct_id)
            lines.append(l_fx)
        else:
            # Debit FX Loss
            l_fx = Line()
            l_fx.Amount = float(-fx_diff)
            l_fx.DetailType = "JournalEntryLineDetail"
            l_fx.JournalEntryLineDetail = JournalEntryLineDetail()
            l_fx.JournalEntryLineDetail.PostingType = "Debit"
            l_fx.JournalEntryLineDetail.AccountRef = Ref(fx_loss_acct_id)
            lines.append(l_fx)

    je.Line = lines
    je.save(qb=qb)
    return je.Id
