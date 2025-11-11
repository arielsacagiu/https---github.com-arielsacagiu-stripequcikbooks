from fastapi import APIRouter, HTTPException
from starlette.responses import RedirectResponse
import os

from intuitlib.client import AuthClient
# from backend.db import models, database  # to save tokens if needed

router = APIRouter()

# Intuit OAuth2 configuration (Client ID/Secret should be in env variables)
CLIENT_ID = os.getenv("QBO_CLIENT_ID", "<your_intuit_client_id>")
CLIENT_SECRET = os.getenv("QBO_CLIENT_SECRET", "<your_intuit_client_secret>")
REDIRECT_URI = os.getenv("QBO_REDIRECT_URI", "http://localhost:8000/qbo/callback")
ENVIRONMENT = os.getenv("QBO_ENV", "production")  # or "sandbox"

# Step 1: Redirect user to QuickBooks Online OAuth authorization URL
@router.get("/connect")
def connect_to_quickbooks():
    auth_client = AuthClient(
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
        environment=ENVIRONMENT,
        redirect_uri=REDIRECT_URI,
    )
    # Generate the authorization URL where the user will login and authorize the app
    auth_url = auth_client.get_authorization_url([
        "com.intuit.quickbooks.accounting"], state="QBO")
    # Redirect the user's browser to the Intuit auth page
    return RedirectResponse(auth_url)

# Step 2: OAuth callback URL that Intuit will redirect to after user authorizes
@router.get("/callback")
def quickbooks_oauth_callback(code: str = None, realmId: str = None, state: str = None):
    if not code or not realmId:
        raise HTTPException(status_code=400, detail="Missing code or realmId from QBO OAuth")
    auth_client = AuthClient(
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
        environment=ENVIRONMENT,
        redirect_uri=REDIRECT_URI,
    )
    # Exchange the authorization code for access and refresh tokens
    try:
        auth_client.get_bearer_token(code)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"OAuth token exchange failed: {e}")

    # At this point, auth_client.access_token and auth_client.refresh_token are set.
    # We should store the refresh_token and realmId (company ID) securely for future API calls.
    refresh_token = auth_client.refresh_token
    company_id = realmId
    # TODO: Save refresh_token and company_id to database for the authenticated user/organization.

    return {"status": "connected", "realm_id": company_id}
