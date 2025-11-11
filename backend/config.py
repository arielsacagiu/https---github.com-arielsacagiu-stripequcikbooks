"""
Configuration settings for environment variables and API credentials.
"""
import os

# Database connection URL
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/postgres")

# Application secret (for JWT signing)
SECRET_KEY = os.getenv("SECRET_KEY", "supersecretjwtkey")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24  # 24 hours token validity

# Stripe OAuth application credentials
STRIPE_CLIENT_ID = os.getenv("STRIPE_CLIENT_ID")
STRIPE_CLIENT_SECRET = os.getenv("STRIPE_CLIENT_SECRET")

# QuickBooks OAuth application credentials
QBO_CLIENT_ID = os.getenv("QUICKBOOKS_CLIENT_ID")
QBO_CLIENT_SECRET = os.getenv("QUICKBOOKS_CLIENT_SECRET")

# OAuth redirect URLs (should be registered in the Stripe/Intuit dev settings)
BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")
STRIPE_REDIRECT_URI = f"{BACKEND_URL}/integrations/stripe/callback"
QBO_REDIRECT_URI = f"{BACKEND_URL}/integrations/quickbooks/callback"

# Frontend URL (for redirecting after OAuth)
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:3000")
