BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> a1b2c3d4e5f6

ALTER TABLE organizations ADD COLUMN allow_sales_receipt_fallback BOOLEAN;

ALTER TABLE organizations ADD COLUMN auto_create_customers BOOLEAN;

ALTER TABLE organizations ADD COLUMN dedupe_enabled BOOLEAN;

ALTER TABLE organizations ADD COLUMN dedupe_amount_tolerance FLOAT;

ALTER TABLE organizations ADD COLUMN dedupe_day_window INTEGER;

ALTER TABLE stripe_accounts ADD COLUMN webhook_secret TEXT;

INSERT INTO alembic_version (version_num) VALUES ('a1b2c3d4e5f6') RETURNING alembic_version.version_num;

COMMIT;

