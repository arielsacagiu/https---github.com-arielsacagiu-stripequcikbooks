from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = 'a1b2c3d4e5f6'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # organizations
    op.add_column('organizations', sa.Column('allow_sales_receipt_fallback', sa.Boolean(), nullable=True))
    op.add_column('organizations', sa.Column('auto_create_customers', sa.Boolean(), nullable=True))
    op.add_column('organizations', sa.Column('dedupe_enabled', sa.Boolean(), nullable=True))
    op.add_column('organizations', sa.Column('dedupe_amount_tolerance', sa.Float(), nullable=True))
    op.add_column('organizations', sa.Column('dedupe_day_window', sa.Integer(), nullable=True))

    # stripe_accounts
    op.add_column('stripe_accounts', sa.Column('webhook_secret', sa.Text(), nullable=True))


def downgrade():
    # stripe_accounts
    op.drop_column('stripe_accounts', 'webhook_secret')

    # organizations
    op.drop_column('organizations', 'dedupe_day_window')
    op.drop_column('organizations', 'dedupe_amount_tolerance')
    op.drop_column('organizations', 'dedupe_enabled')
    op.drop_column('organizations', 'auto_create_customers')
    op.drop_column('organizations', 'allow_sales_receipt_fallback')
