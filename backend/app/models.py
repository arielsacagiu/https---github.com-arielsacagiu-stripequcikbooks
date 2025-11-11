from sqlalchemy import (
    Column, Integer, String, Boolean, DateTime, ForeignKey, Enum, Text, Float, UniqueConstraint, Index
)
from sqlalchemy.orm import relationship
from datetime import datetime, timezone
import enum
from .database import Base

def now_utc():
    return datetime.now(timezone.utc)

class UserRole(enum.Enum):
    ADMIN = "admin"
    ACCOUNTANT = "accountant"
    VIEWER = "viewer"

class Organization(Base):
    __tablename__ = "organizations"
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True, nullable=False)
    created_at = Column(DateTime, default=now_utc)
    sync_interval_hours = Column(Integer, default=24)
    home_currency = Column(String, default="USD")
    allow_sales_receipt_fallback = Column(Boolean, default=True)
    auto_create_customers = Column(Boolean, default=True)
    dedupe_enabled = Column(Boolean, default=True)
    dedupe_amount_tolerance = Column(Float, default=0.5)
    dedupe_day_window = Column(Integer, default=3)
    # Sync mode: per-transaction into clearing vs summary per payout
    class SyncMode(enum.Enum):
        TRANSACTION = "transaction"
        SUMMARY_PAYOUT = "summary_payout"
    sync_mode = Column(Enum(SyncMode), default=SyncMode.TRANSACTION, nullable=False)

    users = relationship("User", back_populates="organization")
    stripe_account = relationship("StripeAccount", uselist=False, back_populates="organization")
    qbo_account = relationship("QuickBooksAccount", uselist=False, back_populates="organization")

    @property
    def is_summary_mode(self) -> bool:
        try:
            return self.sync_mode == self.SyncMode.SUMMARY_PAYOUT
        except Exception:
            return str(self.sync_mode) == "SUMMARY_PAYOUT"

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    email = Column(String, unique=True, index=True, nullable=False)
    password_hash = Column(String, nullable=False)
    role = Column(Enum(UserRole), default=UserRole.ADMIN, nullable=False)
    email_notifications = Column(Boolean, default=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), nullable=False)
    created_at = Column(DateTime, default=now_utc)

    organization = relationship("Organization", back_populates="users")

class StripeAccount(Base):
    __tablename__ = "stripe_accounts"
    id = Column(Integer, primary_key=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), unique=True)
    stripe_account_id = Column(String, nullable=True)
    access_token = Column(Text, nullable=True)
    refresh_token = Column(Text, nullable=True)
    connected = Column(Boolean, default=False)
    webhook_secret = Column(Text, nullable=True)

    organization = relationship("Organization", back_populates="stripe_account")

class QuickBooksAccount(Base):
    __tablename__ = "qbo_accounts"
    id = Column(Integer, primary_key=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), unique=True)
    realm_id = Column(String, nullable=True)
    access_token = Column(Text, nullable=True)
    refresh_token = Column(Text, nullable=True)
    connected = Column(Boolean, default=False)

    organization = relationship("Organization", back_populates="qbo_account")

class StripeQBORecord(Base):
    __tablename__ = "stripe_qbo_records"
    id = Column(Integer, primary_key=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), index=True)
    stripe_id = Column(String, index=True, nullable=False)
    qbo_id = Column(String, nullable=True)
    type = Column(String, nullable=False)    # "charge", "refund", "payout"
    status = Column(String, nullable=False)  # "matched", "new_receipt", etc.
    needs_review = Column(Boolean, default=False)
    amount = Column(Float, default=0.0)
    currency = Column(String, default="usd")
    created_at = Column(DateTime, default=now_utc)
    __table_args__ = (
        UniqueConstraint("stripe_id", "type", name="uq_stripeqbo_stripe_type"),
        Index("idx_stripe_id", "stripe_id"),
    )

class SyncExceptionType(enum.Enum):
    UNMATCHED_INVOICE = "UNMATCHED_INVOICE"
    DUPLICATE_PAYMENT = "DUPLICATE_PAYMENT"
    UNMAPPED_FEE = "UNMAPPED_FEE"
    MISSING_PAYOUT = "MISSING_PAYOUT"

class SyncException(Base):
    __tablename__ = "sync_exceptions"
    id = Column(Integer, primary_key=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), index=True)
    stripe_object_id = Column(String, nullable=True)
    qbo_ref = Column(String, nullable=True)
    type = Column(Enum(SyncExceptionType), nullable=False)
    message = Column(Text, nullable=False)
    resolved = Column(Boolean, default=False)
    resolution_notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=now_utc)
    resolved_at = Column(DateTime, nullable=True)

class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    action = Column(String, nullable=False)
    details = Column(Text, nullable=True)
    created_at = Column(DateTime, default=now_utc)
