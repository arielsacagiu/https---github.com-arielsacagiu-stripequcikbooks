from datetime import datetime, timezone
from sqlalchemy.orm import Session
from ..database import SessionLocal
from ..models import Organization, User, UserRole, SyncException
from ..notifications import send_email


def _build_digest(db: Session, org: Organization) -> str:
    rows = db.query(SyncException).filter_by(org_id=org.id, resolved=False).order_by(SyncException.created_at.desc()).all()
    if not rows:
        return "No unresolved exceptions."
    lines = [
        f"Stripe ↔ QuickBooks Exception Digest for {org.name}",
        f"Generated at: {datetime.now(timezone.utc).isoformat()}\n",
        f"Total unresolved: {len(rows)}\n",
    ]
    for r in rows[:50]:  # cap to keep emails small
        lines.append(
            f"- [{r.type.value if hasattr(r.type, 'value') else r.type}] id={r.id} stripe={r.stripe_object_id or '-'} qbo={r.qbo_ref or '-'}: {r.message}"
        )
    if len(rows) > 50:
        lines.append(f"... and {len(rows) - 50} more")
    return "\n".join(lines)


def send_exception_digest_for_org(org_id: int):
    db: Session = SessionLocal()
    try:
        org = db.get(Organization, org_id)
        if not org:
            return
        body = _build_digest(db, org)
        # Send to all admins with notifications enabled
        admins = (
            db.query(User)
            .filter(User.org_id == org.id, User.role == UserRole.ADMIN, User.email_notifications == True)
            .all()
        )
        subject = f"Stripe-QBO Exception Digest - {org.name}"
        for u in admins:
            if u.email:
                send_email(u.email, subject, body)
    finally:
        db.close()
