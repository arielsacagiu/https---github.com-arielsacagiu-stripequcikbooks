from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.jobstores.redis import RedisJobStore
import os
from urllib.parse import urlparse
from .config import settings
from .logging_config import configure_logging
from .database import Base, engine, SessionLocal
from .models import Organization
from .routers import auth, stripe_webhook, qbo_oauth, integrations, exceptions, reports, sync
from .services.sync_service import run_sync_for_org
from .services.exception_digest_service import send_exception_digest_for_org
from slowapi.middleware import SlowAPIMiddleware
from .rate_limit import limiter, _rate_limit_exceeded_handler, RateLimitExceeded
from starlette.middleware.proxy_headers import ProxyHeadersMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

configure_logging()
redis_url = os.getenv("REDIS_URL", "redis://redis:6379/0")
_ru = urlparse(redis_url)
jobstores = {
    "default": RedisJobStore(host=_ru.hostname or "redis", port=_ru.port or 6379, db=int((_ru.path or "/0").lstrip("/")), password=_ru.password)
}
scheduler = AsyncIOScheduler(jobstores=jobstores)

def init_scheduler():
    db = SessionLocal()
    try:
        orgs = db.query(Organization).all()
        for org in orgs:
            job_id = f"sync_org_{org.id}"
            scheduler.add_job(
                run_sync_for_org,
                IntervalTrigger(hours=org.sync_interval_hours),
                args=[org.id],
                id=job_id,
                replace_existing=True,
            )
            # Daily exception digest
            digest_job_id = f"digest_org_{org.id}"
            scheduler.add_job(
                send_exception_digest_for_org,
                IntervalTrigger(hours=24),
                args=[org.id],
                id=digest_job_id,
                replace_existing=True,
            )
    finally:
        db.close()

app = FastAPI(title="Stripe-QBO SaaS")
trusted_ips = [h.strip() for h in (settings.PROXY_TRUSTED_IPS or "").split(",") if h.strip()] or None
app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=trusted_ips)
allowed_hosts = [h.strip() for h in (settings.TRUSTED_HOSTS or "").split(",") if h.strip()] or ["*"]
app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_URL, "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

Base.metadata.create_all(bind=engine)

# wire scheduler into /sync router
sync.scheduler = scheduler

app.include_router(auth.router)
app.include_router(stripe_webhook.router)
app.include_router(qbo_oauth.router)
app.include_router(integrations.router)
app.include_router(exceptions.router)
app.include_router(reports.router)
app.include_router(sync.router)

@app.on_event("startup")
def on_startup():
    db = SessionLocal()
    try:
        if not db.query(Organization).first():
            db.add(Organization(name="Default Org"))
            db.commit()
    finally:
        db.close()
    init_scheduler()
    scheduler.start()

@app.on_event("shutdown")
def on_shutdown():
    scheduler.shutdown()

@app.get("/health")
@limiter.limit(lambda: settings.RATE_LIMIT_UI)
def health(request: Request):
    return {"status": "ok"}
