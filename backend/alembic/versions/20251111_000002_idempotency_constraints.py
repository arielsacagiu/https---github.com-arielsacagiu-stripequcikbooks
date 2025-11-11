from alembic import op
import sqlalchemy as sa
from alembic import context

# revision identifiers, used by Alembic.
revision = "b2c3d4e5f6a7"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def _is_sqlite() -> bool:
    try:
        bind = context.get_bind()
        return bind.dialect.name == "sqlite"
    except Exception:
        return False


def upgrade():
    # Best-effort drop of prior unique on stripe_id (may not exist or differ by name).
    if not _is_sqlite():
        # Common Postgres auto-names to try
        op.execute("ALTER TABLE stripe_qbo_records DROP CONSTRAINT IF EXISTS stripe_qbo_records_stripe_id_key")
        op.execute("ALTER TABLE stripe_qbo_records DROP CONSTRAINT IF EXISTS uq_stripe_qbo_records_stripe_id")
        op.execute("ALTER TABLE stripe_qbo_records DROP CONSTRAINT IF EXISTS uq_stripeqbo_stripe_id")
        # Also attempt to drop any unique index names we might have used
        op.execute("DROP INDEX IF EXISTS stripe_qbo_records_stripe_id_key")
        op.execute("DROP INDEX IF EXISTS uq_stripe_qbo_records_stripe_id")
        op.execute("DROP INDEX IF EXISTS uq_stripeqbo_stripe_id")

    # Create composite unique and index
    op.create_unique_constraint("uq_stripeqbo_stripe_type", "stripe_qbo_records", ["stripe_id", "type"]) 
    op.create_index("idx_stripe_id", "stripe_qbo_records", ["stripe_id"]) 


def downgrade():
    # Drop the composite unique and index
    op.drop_index("idx_stripe_id", table_name="stripe_qbo_records")
    op.drop_constraint("uq_stripeqbo_stripe_type", "stripe_qbo_records", type_="unique")
    # We do not recreate the old single-column unique constraint to avoid reintroducing stricter idempotency.
