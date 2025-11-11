import os

class Settings:
    ENV: str = os.getenv("ENV", "dev")

    # Core
    SECRET_KEY: str = os.getenv("SECRET_KEY", "dev_secret")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "1440"))

    # DB
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg2://postgres:postgres@db:5432/stripe_qbo_db",
    )
    DB_POOL_SIZE: int = int(os.getenv("DB_POOL_SIZE", "10"))
    DB_MAX_OVERFLOW: int = int(os.getenv("DB_MAX_OVERFLOW", "20"))
    DB_POOL_TIMEOUT: int = int(os.getenv("DB_POOL_TIMEOUT", "30"))
    DB_POOL_RECYCLE: int = int(os.getenv("DB_POOL_RECYCLE", "1800"))
    DB_POOL_PRE_PING: bool = os.getenv("DB_POOL_PRE_PING", "true").lower() == "true"
    DB_USE_NULLPOOL: bool = os.getenv("DB_USE_NULLPOOL", "false").lower() == "true"

    # Stripe
    STRIPE_API_KEY: str = os.getenv("STRIPE_API_KEY", "")
    STRIPE_WEBHOOK_SECRET: str = os.getenv("STRIPE_WEBHOOK_SECRET", "")
    STRIPE_CLIENT_ID: str = os.getenv("STRIPE_CLIENT_ID", "")

    # QuickBooks
    QBO_CLIENT_ID: str = os.getenv("QBO_CLIENT_ID", "")
    QBO_CLIENT_SECRET: str = os.getenv("QBO_CLIENT_SECRET", "")
    QBO_REDIRECT_URI: str = os.getenv("QBO_REDIRECT_URI", "http://localhost:8000/qbo/callback")
    QBO_ENV: str = os.getenv("QBO_ENV", "sandbox")

    # QBO accounts (per-org overrides via DB; these are defaults)
    QBO_CLEARING_ACCT_ID: str = os.getenv("QBO_CLEARING_ACCT_ID", "0")
    QBO_BANK_ACCT_ID: str = os.getenv("QBO_BANK_ACCT_ID", "0")
    QBO_FEE_ACCT_ID: str = os.getenv("QBO_FEE_ACCT_ID", "0")

    # Email / SMTP
    SMTP_SERVER: str = os.getenv("SMTP_SERVER", "")
    SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USERNAME: str = os.getenv("SMTP_USERNAME", "")
    SMTP_PASSWORD: str = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM: str = os.getenv("SMTP_FROM", "no-reply@example.com")
    SMTP_USE_TLS: bool = os.getenv("SMTP_USE_TLS", "true").lower() == "true"

    # CORS / URLs
    FRONTEND_URL: str = os.getenv("FRONTEND_URL", "http://localhost:5173")
    BACKEND_URL: str = os.getenv("BACKEND_URL", "http://localhost:8000")

    # Rate limiting
    RATE_LIMIT_DEFAULT: str = os.getenv("RATE_LIMIT_DEFAULT", "200/minute")
    RATE_LIMIT_WEBHOOK: str = os.getenv("RATE_LIMIT_WEBHOOK", "60/minute")
    RATE_LIMIT_UI: str = os.getenv("RATE_LIMIT_UI", "300/minute")

    # Cache TTLs (seconds)
    STRIPE_BT_CACHE_TTL: int = int(os.getenv("STRIPE_BT_CACHE_TTL", "600"))
    STRIPE_CUSTOMER_CACHE_TTL: int = int(os.getenv("STRIPE_CUSTOMER_CACHE_TTL", "900"))
    QBO_INVOICE_BY_NUMBER_TTL: int = int(os.getenv("QBO_INVOICE_BY_NUMBER_TTL", "1800"))
    QBO_OPEN_INVOICE_TTL: int = int(os.getenv("QBO_OPEN_INVOICE_TTL", "600"))
    QBO_ACCOUNT_MAPPING_TTL: int = int(os.getenv("QBO_ACCOUNT_MAPPING_TTL", "3600"))
    QBO_PAYOUT_DUPES_TTL: int = int(os.getenv("QBO_PAYOUT_DUPES_TTL", "600"))

    # Proxy / Host security
    TRUSTED_HOSTS: str = os.getenv("TRUSTED_HOSTS", "*")
    PROXY_TRUSTED_IPS: str = os.getenv("PROXY_TRUSTED_IPS", "*")

settings = Settings()
