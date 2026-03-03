from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from apps.api.src.routers import accounts, analytics, jobs, niches, settings_router, videogen

app = FastAPI(title="Arka API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(accounts.router, prefix="/api/v1/accounts", tags=["accounts"])
app.include_router(niches.router, prefix="/api/v1/niches", tags=["niches"])
app.include_router(jobs.router, prefix="/api/v1/jobs", tags=["jobs"])
app.include_router(videogen.router, prefix="/api/v1/videogen", tags=["videogen"])
app.include_router(analytics.router, prefix="/api/v1/analytics", tags=["analytics"])
app.include_router(settings_router.router, prefix="/api/v1/settings", tags=["settings"])


@app.get("/health")
async def health():
    return {"status": "ok", "version": "0.1.0"}
