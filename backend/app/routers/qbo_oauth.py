from fastapi import APIRouter, HTTPException, Depends
from starlette.responses import RedirectResponse
from sqlalchemy.orm import Session
from intuitlib.client import AuthClient
from ..config import settings
from ..database import SessionLocal
from ..deps import get_current_user
from ..models import QuickBooksAccount

router = APIRouter(prefix="/qbo", tags=["quickbooks"])

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

@router.get("/connect")
def connect_qbo(current_user=Depends(get_current_user)):
    auth_client = AuthClient(
        client_id=settings.QBO_CLIENT_ID,
        client_secret=settings.QBO_CLIENT_SECRET,
        environment=settings.QBO_ENV,
        redirect_uri=settings.QBO_REDIRECT_URI,
    )
    url = auth_client.get_authorization_url(["com.intuit.quickbooks.accounting"])
    return RedirectResponse(url)

@router.get("/callback")
def qbo_callback(code: str = None, realmId: str = None,
                 current_user=Depends(get_current_user),
                 db: Session = Depends(get_db)):
    if not code or not realmId:
        raise HTTPException(400, "Missing code/realmId")
    auth_client = AuthClient(
        client_id=settings.QBO_CLIENT_ID,
        client_secret=settings.QBO_CLIENT_SECRET,
        environment=settings.QBO_ENV,
        redirect_uri=settings.QBO_REDIRECT_URI,
    )
    auth_client.get_bearer_token(code)
    qbo = db.query(QuickBooksAccount).filter_by(org_id=current_user.org_id).first()
    if not qbo:
        qbo = QuickBooksAccount(org_id=current_user.org_id)
        db.add(qbo)
    qbo.realm_id = realmId
    qbo.access_token = auth_client.access_token
    qbo.refresh_token = auth_client.refresh_token
    qbo.connected = True
    db.commit()
    return {"status": "connected"}
