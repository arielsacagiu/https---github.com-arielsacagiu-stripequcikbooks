from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from backend.routers import stripe, qbo

app = FastAPI(title="Stripe-QBO Reconciliation API")

# Enable CORS (if a frontend will access the API)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers for Stripe webhooks and QuickBooks OAuth
app.include_router(stripe.router, prefix="/webhook")
app.include_router(qbo.router, prefix="/qbo")

# Health check endpoint
@app.get("/health")
async def health():
    return {"status": "ok"}
