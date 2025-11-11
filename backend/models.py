"""
SQLAlchemy ORM models for the Stripe-QBO reconciliation system.
"""
from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, Boolean, Numeric, JSON
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()

class Organization(Base):
    __tablename__ = "organizations"
    id = Column(Integer, primary_key=True)
    name = Column(String(100), unique=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    sync_interval = Column(Integer, default=24)  # Default to 24 hours
    
    # Relationships
    users = relationship("User", back_populates="organization")
    stripe_accounts = relationship("StripeAccount", back_populates="organization")
    qbo_accounts = relationship("QBOAccount", back_populates="organization")
    sync_jobs = relationship("SyncJob", back_populates="organization")
    stripe_qbo_records = relationship("StripeQBORecord", back_populates="organization")
    sync_exceptions = relationship("SyncException", back_populates="organization")
    audit_logs = relationship("AuditLog", back_populates="organization")

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    first_name = Column(String(100))
    last_name = Column(String(100))
    is_active = Column(Boolean, default=True)
    is_admin = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_login = Column(DateTime)
    org_id = Column(Integer, ForeignKey("organizations.id"), nullable=False)
    
    # Relationships
    organization = relationship("Organization", back_populates="users")

class StripeAccount(Base):
    __tablename__ = "stripe_accounts"
    id = Column(Integer, primary_key=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), nullable=False)
    account_id = Column(String(50), unique=True, nullable=False)  # Stripe account ID (e.g., acct_xxx)
    display_name = Column(String(255))
    email = Column(String(255))
    country = Column(String(2))
    default_currency = Column(String(3))
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    organization = relationship("Organization", back_populates="stripe_accounts")

class QBOAccount(Base):
    __tablename__ = "qbo_accounts"
    id = Column(Integer, primary_key=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), nullable=False)
    realm_id = Column(String(50), nullable=False)  # QBO company ID
    access_token = Column(Text)
    refresh_token = Column(Text)
    token_expiry = Column(DateTime)
    is_connected = Column(Boolean, default=False)
    last_sync = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    organization = relationship("Organization", back_populates="qbo_accounts")

class SyncJob(Base):
    __tablename__ = "sync_jobs"
    id = Column(Integer, primary_key=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), nullable=False)
    job_type = Column(String(50), nullable=False)  # 'initial', 'incremental', 'manual', 'webhook'
    status = Column(String(20), nullable=False)  # 'pending', 'processing', 'completed', 'failed'
    start_time = Column(DateTime, default=datetime.utcnow)
    end_time = Column(DateTime)
    records_processed = Column(Integer, default=0)
    records_created = Column(Integer, default=0)
    records_updated = Column(Integer, default=0)
    records_failed = Column(Integer, default=0)
    error_message = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    organization = relationship("Organization", back_populates="sync_jobs")
    logs = relationship("SyncLog", back_populates="job")

class SyncLog(Base):
    __tablename__ = "sync_logs"
    id = Column(Integer, primary_key=True)
    job_id = Column(Integer, ForeignKey("sync_jobs.id"), nullable=False)
    log_level = Column(String(20), nullable=False)  # 'info', 'warning', 'error', 'debug'
    message = Column(Text, nullable=False)
    details = Column(JSON)  # Store additional context as JSON
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    job = relationship("SyncJob", back_populates="logs")

class StripeQBORecord(Base):
    """
    Maps Stripe transactions to QBO transactions for reconciliation.
    """
    __tablename__ = "stripe_qbo_records"
    id = Column(Integer, primary_key=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), nullable=False)
    
    # Stripe references
    stripe_id = Column(String(50), nullable=False)  # Stripe charge/payment_intent/refund ID
    stripe_type = Column(String(30), nullable=False)  # 'charge', 'refund', 'payout', 'fee', etc.
    stripe_data = Column(JSON)  # Raw Stripe object data
    
    # QBO references
    qbo_entity_type = Column(String(30))  # 'Payment', 'Expense', 'JournalEntry', 'Deposit', etc.
    qbo_entity_id = Column(String(50))    # QBO entity ID
    qbo_data = Column(JSON)  # Raw QBO response data
    
    # Reconciliation details
    amount = Column(Numeric(15, 2))  # In the account's currency
    currency = Column(String(3))
    status = Column(String(20), default="pending")  # 'pending', 'processed', 'failed', 'skipped'
    error_message = Column(Text)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    processed_at = Column(DateTime)
    
    # Relationships
    organization = relationship("Organization", back_populates="stripe_qbo_records")


class SyncException(Base):
    """Tracks reconciliation exceptions that require attention."""
    __tablename__ = "sync_exceptions"
    
    id = Column(Integer, primary_key=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), nullable=False)
    
    # Exception details
    error_type = Column(String(50), nullable=False)  # e.g., 'UNMATCHED_INVOICE', 'DUPLICATE_PAYMENT', etc.
    severity = Column(String(20), default='warning')  # 'info', 'warning', 'error'
    message = Column(Text, nullable=False)
    details = Column(JSON)  # Additional context about the exception
    
    # References to related entities
    stripe_id = Column(String(50))  # Related Stripe object ID
    qbo_id = Column(String(50))     # Related QBO object ID
    
    # Resolution tracking
    is_resolved = Column(Boolean, default=False)
    resolved_at = Column(DateTime)
    resolved_by = Column(Integer, ForeignKey("users.id"))  # User who resolved
    resolution_notes = Column(Text)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    organization = relationship("Organization", back_populates="sync_exceptions")
    resolver = relationship("User")


class AuditLog(Base):
    """Tracks important actions for audit trail and accountability."""
    __tablename__ = "audit_logs"
    
    id = Column(Integer, primary_key=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)  # Null for system actions
    
    # Action details
    action = Column(String(100), nullable=False)  # e.g., 'user_login', 'stripe_connected', 'sync_completed'
    entity_type = Column(String(50))              # e.g., 'User', 'StripeAccount', 'SyncJob'
    entity_id = Column(String(50))                # ID of the affected entity
    
    # Additional context
    ip_address = Column(String(45))  # IPv4 or IPv6
    user_agent = Column(Text)        # Browser/device info
    details = Column(JSON)           # Additional context as JSON
    
    # Timestamp
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    organization = relationship("Organization", back_populates="audit_logs")
    user = relationship("User")
