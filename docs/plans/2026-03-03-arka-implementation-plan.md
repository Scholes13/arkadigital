# Arka Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build a semi-automated agentic social media automation platform that clips YouTube videos, generates AI videos, and publishes shorts to TikTok/YouTube/Instagram/Facebook with self-learning capabilities.

**Architecture:** Hybrid monolith (FastAPI + Next.js) with Celery background workers, PostgreSQL + Redis for state, MinIO for file storage. LLM brain via LiteLLM router. Triple-layer video gen access (API → OAuth → Playwright) with multi-account credit-aware routing.

**Tech Stack:** Python 3.12, FastAPI, Celery, SQLAlchemy, Alembic, LiteLLM, yt-dlp, ffmpeg-python, streamlink, VidGear, fal-ai SDK, Playwright, Next.js 14, Tailwind CSS, shadcn/ui, PostgreSQL 16, Redis 7, MinIO, Docker.

**Design Doc:** `docs/plans/2026-03-03-arka-system-design.md`

---

## Phase Overview

| Phase | Name | Tasks | Focus |
|-------|------|-------|-------|
| 1 | Project Foundation | 1-4 | Monorepo, Docker, DB, shared libs |
| 2 | FastAPI Backend Core | 5-8 | Models, migrations, CRUD APIs, WebSocket |
| 3 | Video Gen Router | 9-13 | Multi-account, triple-layer adapters, credit manager |
| 4 | Clip Engine | 14-17 | yt-dlp, live capture, ffmpeg editing, composer |
| 5 | Agent Orchestrator | 18-21 | LiteLLM brain, ReAct loop, memory, heartbeat |
| 6 | Publishing Engine | 22-25 | TikTok, YouTube, Instagram, Facebook publishers |
| 7 | Analytics & Learning | 26-28 | Performance tracker, trend analyzer, playbook builder |
| 8 | Content Discovery | 29-31 | Watchlist, RSS/API monitor, trending scraper |
| 9 | Celery Workers & Cron | 32-34 | Workers, Celery Beat, heartbeat scheduler |
| 10 | Next.js Dashboard | 35-40 | Auth, dashboard pages, account management, analytics UI |
| 11 | Integration & E2E | 41-43 | Full pipeline tests, Docker compose, production config |

---

## Phase 1: Project Foundation

### Task 1: Initialize Monorepo Structure

**Files:**
- Create: `arka/pyproject.toml` (workspace root)
- Create: `arka/apps/api/pyproject.toml`
- Create: `arka/apps/api/src/__init__.py`
- Create: `arka/apps/api/src/main.py`
- Create: `arka/core/__init__.py`
- Create: `arka/shared/__init__.py`
- Create: `arka/.env.example`
- Create: `arka/.gitignore`
- Create: `arka/Makefile`

**Step 1: Create root pyproject.toml with workspace config**

```toml
[project]
name = "arka"
version = "0.1.0"
requires-python = ">=3.12"

[tool.pytest.ini_options]
testpaths = ["tests"]
asyncio_mode = "auto"

[tool.ruff]
target-version = "py312"
line-length = 100
```

**Step 2: Create FastAPI app entry point**

```python
# apps/api/src/main.py
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="Arka API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/health")
async def health():
    return {"status": "ok", "version": "0.1.0"}
```

**Step 3: Create .env.example with all config keys**

```env
# Database
DATABASE_URL=postgresql+asyncpg://arka:arka@localhost:5432/arka

# Redis
REDIS_URL=redis://localhost:6379/0

# MinIO
MINIO_ENDPOINT=localhost:9000
MINIO_ACCESS_KEY=minioadmin
MINIO_SECRET_KEY=minioadmin
MINIO_BUCKET=arka-media

# LLM (LiteLLM)
OPENAI_API_KEY=
ANTHROPIC_API_KEY=
GEMINI_API_KEY=

# Video Gen Aggregators
FAL_API_KEY=
PIAPI_API_KEY=
WAVESPEED_API_KEY=

# Encryption key for stored credentials
CREDENTIAL_ENCRYPTION_KEY=

# Dashboard
NEXT_PUBLIC_API_URL=http://localhost:8000
```

**Step 4: Create Makefile with dev shortcuts**

```makefile
.PHONY: dev api dashboard test migrate

dev:
	docker compose up -d postgres redis minio

api:
	cd apps/api && uvicorn src.main:app --reload --port 8000

dashboard:
	cd apps/dashboard && npm run dev

test:
	pytest -v

migrate:
	cd apps/api && alembic upgrade head
```

**Step 5: Create .gitignore**

Standard Python + Node.js gitignore: `__pycache__`, `.env`, `node_modules`, `.next`, `*.pyc`, `media/`, `.venv`

**Step 6: Initialize git and commit**

```bash
cd arka
git init
git add .
git commit -m "feat: initialize arka monorepo structure"
```

---

### Task 2: Docker Compose Infrastructure

**Files:**
- Create: `docker-compose.yml`
- Create: `apps/api/Dockerfile`
- Create: `apps/dashboard/Dockerfile`

**Step 1: Write docker-compose.yml**

```yaml
services:
  postgres:
    image: postgres:16-alpine
    environment:
      POSTGRES_DB: arka
      POSTGRES_USER: arka
      POSTGRES_PASSWORD: arka
    ports:
      - "5432:5432"
    volumes:
      - postgres_data:/var/lib/postgresql/data

  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"

  minio:
    image: minio/minio:latest
    command: server /data --console-address ":9001"
    environment:
      MINIO_ROOT_USER: minioadmin
      MINIO_ROOT_PASSWORD: minioadmin
    ports:
      - "9000:9000"
      - "9001:9001"
    volumes:
      - minio_data:/data

  api:
    build:
      context: .
      dockerfile: apps/api/Dockerfile
    ports:
      - "8000:8000"
    env_file: .env
    depends_on:
      - postgres
      - redis
      - minio
    volumes:
      - ./apps/api/src:/app/apps/api/src
      - ./core:/app/core
      - ./shared:/app/shared

  dashboard:
    build:
      context: apps/dashboard
      dockerfile: Dockerfile
    ports:
      - "3000:3000"
    environment:
      NEXT_PUBLIC_API_URL: http://api:8000
    depends_on:
      - api

  worker-clip:
    build:
      context: .
      dockerfile: apps/api/Dockerfile
    command: celery -A core.workers.clip_worker worker -Q clip -l info
    env_file: .env
    depends_on:
      - redis
      - postgres
      - minio

  worker-video:
    build:
      context: .
      dockerfile: apps/api/Dockerfile
    command: celery -A core.workers.videogen_worker worker -Q videogen -l info
    env_file: .env
    depends_on:
      - redis
      - postgres

  worker-publish:
    build:
      context: .
      dockerfile: apps/api/Dockerfile
    command: celery -A core.workers.publish_worker worker -Q publish -l info
    env_file: .env
    depends_on:
      - redis
      - postgres

  worker-analytics:
    build:
      context: .
      dockerfile: apps/api/Dockerfile
    command: celery -A core.workers.analytics_worker worker -Q analytics -l info
    env_file: .env
    depends_on:
      - redis
      - postgres

  scheduler:
    build:
      context: .
      dockerfile: apps/api/Dockerfile
    command: celery -A core.workers.scheduler beat -l info
    env_file: .env
    depends_on:
      - redis

volumes:
  postgres_data:
  minio_data:
```

**Step 2: Write API Dockerfile**

```dockerfile
FROM python:3.12-slim

RUN apt-get update && apt-get install -y ffmpeg && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY apps/api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
ENV PYTHONPATH=/app

CMD ["uvicorn", "apps.api.src.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

**Step 3: Test infrastructure boots**

```bash
docker compose up -d postgres redis minio
docker compose ps  # All should be healthy
```

**Step 4: Commit**

```bash
git add .
git commit -m "feat: add Docker Compose with postgres, redis, minio, workers"
```

---

### Task 3: Shared Libraries — Database, Redis, Storage

**Files:**
- Create: `shared/db/__init__.py`
- Create: `shared/db/session.py`
- Create: `shared/db/base.py`
- Create: `shared/redis_client.py`
- Create: `shared/storage.py`
- Create: `shared/config.py`
- Create: `shared/encryption.py`
- Test: `tests/shared/test_config.py`
- Test: `tests/shared/test_encryption.py`

**Step 1: Write failing test for config loading**

```python
# tests/shared/test_config.py
from shared.config import Settings

def test_settings_loads_defaults():
    settings = Settings(
        DATABASE_URL="postgresql+asyncpg://test:test@localhost/test",
        REDIS_URL="redis://localhost:6379/0",
        CREDENTIAL_ENCRYPTION_KEY="test-key-32-chars-long-enough!!"
    )
    assert settings.DATABASE_URL.startswith("postgresql")
    assert settings.REDIS_URL.startswith("redis")
```

**Step 2: Run test, verify FAIL**

```bash
pytest tests/shared/test_config.py -v
```

**Step 3: Implement config**

```python
# shared/config.py
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    # Database
    DATABASE_URL: str = "postgresql+asyncpg://arka:arka@localhost:5432/arka"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # MinIO
    MINIO_ENDPOINT: str = "localhost:9000"
    MINIO_ACCESS_KEY: str = "minioadmin"
    MINIO_SECRET_KEY: str = "minioadmin"
    MINIO_BUCKET: str = "arka-media"

    # LLM
    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""
    GEMINI_API_KEY: str = ""

    # Video Gen Aggregators
    FAL_API_KEY: str = ""
    PIAPI_API_KEY: str = ""
    WAVESPEED_API_KEY: str = ""

    # Security
    CREDENTIAL_ENCRYPTION_KEY: str = ""

    class Config:
        env_file = ".env"

settings = Settings()
```

**Step 4: Write failing test for encryption**

```python
# tests/shared/test_encryption.py
from shared.encryption import encrypt_credentials, decrypt_credentials

def test_encrypt_decrypt_roundtrip():
    key = "test-key-32-chars-long-enough!!"
    original = "my-secret-api-key-12345"
    encrypted = encrypt_credentials(original, key)
    assert encrypted != original
    decrypted = decrypt_credentials(encrypted, key)
    assert decrypted == original
```

**Step 5: Implement encryption**

```python
# shared/encryption.py
from cryptography.fernet import Fernet
import base64, hashlib

def _get_fernet(key: str) -> Fernet:
    key_bytes = hashlib.sha256(key.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key_bytes))

def encrypt_credentials(plaintext: str, key: str) -> str:
    f = _get_fernet(key)
    return f.encrypt(plaintext.encode()).decode()

def decrypt_credentials(ciphertext: str, key: str) -> str:
    f = _get_fernet(key)
    return f.decrypt(ciphertext.encode()).decode()
```

**Step 6: Implement DB session, Redis, Storage**

```python
# shared/db/base.py
from sqlalchemy.orm import DeclarativeBase

class Base(DeclarativeBase):
    pass
```

```python
# shared/db/session.py
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from shared.config import settings

engine = create_async_engine(settings.DATABASE_URL)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

async def get_db():
    async with async_session() as session:
        yield session
```

```python
# shared/redis_client.py
import redis.asyncio as redis
from shared.config import settings

redis_client = redis.from_url(settings.REDIS_URL, decode_responses=True)
```

```python
# shared/storage.py
from minio import Minio
from shared.config import settings

minio_client = Minio(
    settings.MINIO_ENDPOINT,
    access_key=settings.MINIO_ACCESS_KEY,
    secret_key=settings.MINIO_SECRET_KEY,
    secure=False,
)

def ensure_bucket():
    if not minio_client.bucket_exists(settings.MINIO_BUCKET):
        minio_client.make_bucket(settings.MINIO_BUCKET)

def upload_file(file_path: str, object_name: str) -> str:
    ensure_bucket()
    minio_client.fput_object(settings.MINIO_BUCKET, object_name, file_path)
    return f"{settings.MINIO_ENDPOINT}/{settings.MINIO_BUCKET}/{object_name}"

def download_file(object_name: str, file_path: str):
    minio_client.fget_object(settings.MINIO_BUCKET, object_name, file_path)
```

**Step 7: Run all tests, commit**

```bash
pytest tests/shared/ -v
git add .
git commit -m "feat: add shared libs — config, encryption, db session, redis, minio storage"
```

---

### Task 4: Alembic Migrations Setup

**Files:**
- Create: `apps/api/alembic.ini`
- Create: `apps/api/alembic/env.py`
- Create: `apps/api/alembic/versions/` (directory)

**Step 1: Initialize Alembic**

```bash
cd apps/api
alembic init alembic
```

**Step 2: Configure alembic/env.py to use async engine and import all models**

Point `sqlalchemy.url` at `settings.DATABASE_URL`. Import `shared.db.base.Base` as `target_metadata`.

**Step 3: Verify migration infra works**

```bash
alembic revision --autogenerate -m "initial"  # Should be empty
alembic upgrade head
```

**Step 4: Commit**

```bash
git add .
git commit -m "feat: setup Alembic migrations with async PostgreSQL"
```

---

## Phase 2: FastAPI Backend Core

### Task 5: SQLAlchemy Models — All Tables

**Files:**
- Create: `apps/api/src/models/__init__.py`
- Create: `apps/api/src/models/account.py`
- Create: `apps/api/src/models/niche.py`
- Create: `apps/api/src/models/job.py`
- Create: `apps/api/src/models/post_metric.py`
- Create: `apps/api/src/models/niche_playbook.py`
- Create: `apps/api/src/models/trending.py`
- Create: `apps/api/src/models/agent_memory.py`
- Create: `apps/api/src/models/cron_job.py`
- Create: `apps/api/src/models/videogen_account.py`
- Create: `apps/api/src/models/provider_model.py`
- Create: `apps/api/src/models/videogen_usage.py`
- Create: `apps/api/src/models/videogen_budget.py`
- Test: `tests/api/models/test_models.py`

**Step 1: Write test that models can be imported and have correct table names**

```python
# tests/api/models/test_models.py
def test_all_models_importable():
    from apps.api.src.models.account import Account
    from apps.api.src.models.niche import Niche
    from apps.api.src.models.job import Job
    from apps.api.src.models.videogen_account import VideoGenAccount
    from apps.api.src.models.provider_model import ProviderModel

    assert Account.__tablename__ == "accounts"
    assert Niche.__tablename__ == "niches"
    assert Job.__tablename__ == "jobs"
    assert VideoGenAccount.__tablename__ == "videogen_accounts"
    assert ProviderModel.__tablename__ == "provider_models"
```

**Step 2: Implement all models per design doc Section 6**

Each model maps to the schema in the design doc. Key models:

- `Account` — social media publishing accounts
- `Niche` — niche configurations with watchlist, keywords, schedule
- `Job` — content processing jobs (clip, generate, publish)
- `PostMetric` — 30-day post performance tracking
- `NichePlaybook` — permanent evolving niche insights
- `Trending` — trending hashtag snapshots
- `AgentMemory` — key-value agent memory
- `CronJob` — scheduled task definitions
- `VideoGenAccount` — multi-account video gen (all 3 layers)
- `ProviderModel` — model capabilities index
- `VideoGenUsageLog` — credit usage log
- `VideoGenBudget` — daily budget tracking

Use `ARRAY` type for PostgreSQL array columns (hashtags, models_available, etc.).
Use `JSON` type for flexible metadata fields.

**Step 3: Generate and run migration**

```bash
alembic revision --autogenerate -m "add all core tables"
alembic upgrade head
```

**Step 4: Run test, commit**

```bash
pytest tests/api/models/ -v
git add .
git commit -m "feat: add all SQLAlchemy models — accounts, niches, jobs, videogen, analytics"
```

---

### Task 6: Pydantic Schemas

**Files:**
- Create: `apps/api/src/schemas/__init__.py`
- Create: `apps/api/src/schemas/account.py`
- Create: `apps/api/src/schemas/niche.py`
- Create: `apps/api/src/schemas/job.py`
- Create: `apps/api/src/schemas/videogen.py`
- Create: `apps/api/src/schemas/analytics.py`
- Test: `tests/api/schemas/test_schemas.py`

**Step 1: Write test for schema validation**

```python
# tests/api/schemas/test_schemas.py
from apps.api.src.schemas.videogen import VideoGenAccountCreate

def test_videogen_account_schema_validates():
    account = VideoGenAccountCreate(
        provider="kling",
        access_layer="api",
        account_type="api_key",
        account_name="My Kling API",
        credentials="sk-test-key",
        models_available=["kling_3.0"],
        quality_tier="premium",
    )
    assert account.provider == "kling"
    assert account.access_layer == "api"

def test_videogen_account_rejects_invalid_provider():
    import pytest
    with pytest.raises(Exception):
        VideoGenAccountCreate(
            provider="invalid_provider",
            access_layer="api",
            account_type="api_key",
            account_name="Bad",
            credentials="x",
        )
```

**Step 2: Implement schemas**

Use Pydantic v2 with:
- Enum validators for `provider` (kling, sora, veo, pika, runway, luma, seedance, wan, hailuo)
- Enum validators for `access_layer` (api, oauth, playwright)
- Enum validators for `platform` (tiktok, youtube, instagram, facebook)
- `Create`, `Update`, `Response` variants per resource

**Step 3: Run tests, commit**

```bash
pytest tests/api/schemas/ -v
git add .
git commit -m "feat: add Pydantic schemas with validation for all resources"
```

---

### Task 7: CRUD API Endpoints

**Files:**
- Create: `apps/api/src/routers/__init__.py`
- Create: `apps/api/src/routers/accounts.py`
- Create: `apps/api/src/routers/niches.py`
- Create: `apps/api/src/routers/jobs.py`
- Create: `apps/api/src/routers/videogen.py`
- Create: `apps/api/src/routers/analytics.py`
- Create: `apps/api/src/routers/settings_router.py`
- Modify: `apps/api/src/main.py` (register routers)
- Test: `tests/api/routers/test_videogen.py`
- Test: `tests/api/routers/test_accounts.py`

**Step 1: Write test for videogen accounts CRUD**

```python
# tests/api/routers/test_videogen.py
import pytest
from httpx import AsyncClient, ASGITransport
from apps.api.src.main import app

@pytest.mark.asyncio
async def test_create_videogen_account():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/api/v1/videogen/accounts", json={
            "provider": "fal",
            "access_layer": "api",
            "account_type": "api_key",
            "account_name": "fal.ai Main",
            "credentials": "fal-test-key",
            "models_available": ["kling_3.0", "sora_2", "wan_2.6"],
            "quality_tier": "premium",
        })
        assert resp.status_code == 201
        data = resp.json()
        assert data["provider"] == "fal"
        assert "credentials" not in data  # Should not leak credentials
```

**Step 2: Implement CRUD routers**

Standard FastAPI async CRUD patterns:
- `POST /api/v1/videogen/accounts` — create (encrypt credentials on save)
- `GET /api/v1/videogen/accounts` — list all (never return credentials)
- `GET /api/v1/videogen/accounts/{id}` — get one
- `PATCH /api/v1/videogen/accounts/{id}` — update
- `DELETE /api/v1/videogen/accounts/{id}` — delete
- `GET /api/v1/videogen/accounts/{id}/credits` — check credit balance
- Similar patterns for accounts, niches, jobs, analytics

**Step 3: Register all routers in main.py**

```python
# apps/api/src/main.py — add after app creation
from apps.api.src.routers import accounts, niches, jobs, videogen, analytics

app.include_router(accounts.router, prefix="/api/v1/accounts", tags=["accounts"])
app.include_router(niches.router, prefix="/api/v1/niches", tags=["niches"])
app.include_router(jobs.router, prefix="/api/v1/jobs", tags=["jobs"])
app.include_router(videogen.router, prefix="/api/v1/videogen", tags=["videogen"])
app.include_router(analytics.router, prefix="/api/v1/analytics", tags=["analytics"])
```

**Step 4: Run tests, commit**

```bash
pytest tests/api/routers/ -v
git add .
git commit -m "feat: add CRUD API endpoints for all resources"
```

---

### Task 8: WebSocket Real-Time Updates

**Files:**
- Create: `apps/api/src/websocket/__init__.py`
- Create: `apps/api/src/websocket/manager.py`
- Create: `apps/api/src/websocket/events.py`
- Modify: `apps/api/src/main.py` (mount websocket)
- Test: `tests/api/websocket/test_ws.py`

**Step 1: Write test for WebSocket connection**

```python
# tests/api/websocket/test_ws.py
import pytest
from httpx import ASGITransport
from starlette.testclient import TestClient
from apps.api.src.main import app

def test_websocket_connects():
    client = TestClient(app)
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "subscribe", "channel": "jobs"})
        # Should not raise
```

**Step 2: Implement ConnectionManager with pub/sub channels**

Channels: `jobs`, `credits`, `analytics`, `alerts`. Clients subscribe to channels. Workers publish events via Redis pub/sub which the WS manager relays.

**Step 3: Run tests, commit**

```bash
pytest tests/api/websocket/ -v
git add .
git commit -m "feat: add WebSocket manager with channel pub/sub"
```

---

## Phase 3: Video Gen Router (Triple-Layer Multi-Account)

### Task 9: BaseAdapter + Provider Model Registry

**Files:**
- Create: `core/videogen/__init__.py`
- Create: `core/videogen/adapters/__init__.py`
- Create: `core/videogen/adapters/base.py`
- Create: `core/videogen/models_registry.py`
- Test: `tests/core/videogen/test_base_adapter.py`

**Step 1: Write test for BaseAdapter interface**

```python
# tests/core/videogen/test_base_adapter.py
import pytest
from core.videogen.adapters.base import BaseAdapter

def test_base_adapter_cannot_be_instantiated():
    with pytest.raises(TypeError):
        BaseAdapter()

def test_base_adapter_defines_required_methods():
    assert hasattr(BaseAdapter, "generate")
    assert hasattr(BaseAdapter, "check_credits")
    assert hasattr(BaseAdapter, "get_status")
    assert hasattr(BaseAdapter, "download")
```

**Step 2: Implement BaseAdapter ABC**

```python
# core/videogen/adapters/base.py
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum

class GenerationMode(str, Enum):
    T2V = "t2v"  # text to video
    I2V = "i2v"  # image to video
    T2I2V = "t2i2v"  # text to image to video

class BudgetMode(str, Enum):
    PREMIUM = "premium"
    STANDARD = "standard"
    BUDGET = "budget"
    FREE = "free"

@dataclass
class GenerationRequest:
    prompt: str
    mode: GenerationMode = GenerationMode.T2V
    duration: int = 5  # seconds
    resolution: str = "1080p"
    aspect_ratio: str = "9:16"
    image_url: str | None = None  # for I2V
    style_hint: str | None = None  # e.g. "cinematic", "viral"

@dataclass
class GenerationResult:
    job_id: str
    status: str  # "pending", "processing", "completed", "failed"
    video_url: str | None = None
    cost: float = 0.0
    duration_seconds: float = 0.0
    error: str | None = None

@dataclass
class CreditInfo:
    balance: float
    unit: str  # "usd", "credits", "generations", "seconds"
    daily_remaining: float | None = None
    monthly_remaining: float | None = None

class BaseAdapter(ABC):
    @abstractmethod
    async def generate(self, request: GenerationRequest) -> GenerationResult: ...

    @abstractmethod
    async def check_credits(self) -> CreditInfo: ...

    @abstractmethod
    async def get_status(self, job_id: str) -> GenerationResult: ...

    @abstractmethod
    async def download(self, job_id: str, output_path: str) -> str: ...
```

**Step 3: Implement provider model registry (static data)**

```python
# core/videogen/models_registry.py
# Contains quality scores, cost estimates, best-for tags per model.
# Loaded from DB (provider_models table) at startup, with hardcoded fallbacks.
```

**Step 4: Run tests, commit**

```bash
pytest tests/core/videogen/test_base_adapter.py -v
git add .
git commit -m "feat: add BaseAdapter ABC and GenerationRequest/Result dataclasses"
```

---

### Task 10: fal.ai Adapter (Layer 1)

**Files:**
- Create: `core/videogen/adapters/fal_adapter.py`
- Test: `tests/core/videogen/adapters/test_fal_adapter.py`

**Step 1: Write test with mocked fal.ai SDK**

```python
# tests/core/videogen/adapters/test_fal_adapter.py
import pytest
from unittest.mock import AsyncMock, patch
from core.videogen.adapters.fal_adapter import FalAdapter
from core.videogen.adapters.base import GenerationRequest, GenerationMode

@pytest.mark.asyncio
async def test_fal_adapter_generates_video():
    adapter = FalAdapter(api_key="test-key", model="kling_3.0")

    with patch.object(adapter, "_submit_job", new_callable=AsyncMock) as mock_submit:
        mock_submit.return_value = {"request_id": "job-123", "status": "QUEUED"}

        result = await adapter.generate(GenerationRequest(
            prompt="A cat playing piano",
            mode=GenerationMode.T2V,
            duration=5,
        ))

        assert result.job_id == "job-123"
        mock_submit.assert_called_once()
```

**Step 2: Implement FalAdapter using fal-client SDK**

Map each provider model to the correct fal.ai endpoint:
- Kling 3.0 → `fal-ai/kling-video/v2`
- Sora 2 → `fal-ai/sora`
- Veo 3.1 → `fal-ai/veo`
- Wan 2.6 → `fal-ai/wan/v2.6`
- Pika 2.2 → `fal-ai/pika/v2.2`
- Runway Gen-4 → `fal-ai/runway-gen4`

Check fal.ai docs for exact endpoint names before implementation.

**Step 3: Run tests, commit**

```bash
pytest tests/core/videogen/adapters/test_fal_adapter.py -v
git add .
git commit -m "feat: add fal.ai adapter with model endpoint mapping"
```

---

### Task 11: PiAPI + WaveSpeed + Direct Adapters (Layer 1)

**Files:**
- Create: `core/videogen/adapters/piapi_adapter.py`
- Create: `core/videogen/adapters/wavespeed_adapter.py`
- Create: `core/videogen/adapters/runway_adapter.py`
- Create: `core/videogen/adapters/sora_adapter.py`
- Create: `core/videogen/adapters/veo_adapter.py`
- Create: `core/videogen/adapters/hailuo_adapter.py`
- Test: `tests/core/videogen/adapters/test_piapi_adapter.py`

Same pattern as Task 10 — each adapter implements `BaseAdapter` with provider-specific API calls. All use `httpx.AsyncClient` for HTTP requests.

Key differences:
- **PiAPI**: supports both PPU (credits) and BYOA (seat-based). Different auth headers.
- **WaveSpeed**: REST API with job polling.
- **Runway/Sora/Veo/Hailuo**: Each has its own official API format.

**Step 1: Write tests with mocked HTTP responses per adapter**
**Step 2: Implement each adapter**
**Step 3: Run tests, commit**

```bash
pytest tests/core/videogen/adapters/ -v
git add .
git commit -m "feat: add PiAPI, WaveSpeed, Runway, Sora, Veo, Hailuo adapters"
```

---

### Task 12: Playwright Adapter (Layer 2/3) + OAuth

**Files:**
- Create: `core/videogen/adapters/playwright_adapter.py`
- Create: `core/videogen/oauth/__init__.py`
- Create: `core/videogen/oauth/base.py`
- Create: `core/videogen/oauth/google_oauth.py`
- Create: `core/videogen/oauth/openai_oauth.py`
- Create: `core/videogen/oauth/email_login.py`
- Test: `tests/core/videogen/test_playwright_adapter.py`

**Step 1: Write test for OAuth session management**

```python
# tests/core/videogen/test_playwright_adapter.py
from core.videogen.oauth.base import OAuthSessionManager

def test_session_manager_detects_expired():
    from datetime import datetime, timedelta
    mgr = OAuthSessionManager()
    mgr.set_session("acc_1", {"cookie": "abc"}, expires_at=datetime.utcnow() - timedelta(hours=1))
    assert mgr.is_expired("acc_1") is True

def test_session_manager_valid_session():
    from datetime import datetime, timedelta
    mgr = OAuthSessionManager()
    mgr.set_session("acc_2", {"cookie": "xyz"}, expires_at=datetime.utcnow() + timedelta(hours=24))
    assert mgr.is_expired("acc_2") is False
    assert mgr.get_session("acc_2")["cookie"] == "xyz"
```

**Step 2: Implement OAuthSessionManager**

Stores session data (cookies/tokens) with expiration. Persists to DB (`videogen_accounts.session_data`). Refreshes via Playwright when expired.

**Step 3: Implement PlaywrightAdapter — generic browser automation**

Per-provider page objects:
- `pika.art`: login → /generate → fill prompt → submit → poll → download
- `klingai.com`: login → create → fill → submit → poll → download
- `sora.com`: login → generate → fill → submit → poll → download
- etc.

Each provider has a `PageObject` class that encapsulates selectors and flows. This is the most fragile layer — selectors may break on UI updates.

**Step 4: Run tests, commit**

```bash
pytest tests/core/videogen/test_playwright_adapter.py -v
git add .
git commit -m "feat: add Playwright adapter with OAuth session management"
```

---

### Task 13: Smart Router + Credit Manager

**Files:**
- Create: `core/videogen/router.py`
- Create: `core/videogen/credit_manager.py`
- Create: `core/videogen/account_pool.py`
- Test: `tests/core/videogen/test_router.py`
- Test: `tests/core/videogen/test_credit_manager.py`

**Step 1: Write test for credit manager**

```python
# tests/core/videogen/test_credit_manager.py
import pytest
from core.videogen.credit_manager import CreditManager

@pytest.mark.asyncio
async def test_credit_snapshot_format():
    """Credit snapshot should be a string suitable for LLM context injection."""
    mgr = CreditManager()
    # Mock DB with test accounts
    snapshot = await mgr.get_credit_snapshot(mock_db_session)
    assert "API Accounts" in snapshot or "Available" in snapshot
    assert "$" in snapshot or "credits" in snapshot
```

**Step 2: Write test for smart router**

```python
# tests/core/videogen/test_router.py
import pytest
from core.videogen.router import VideoGenRouter
from core.videogen.adapters.base import GenerationRequest, BudgetMode

@pytest.mark.asyncio
async def test_router_prefers_api_over_playwright():
    router = VideoGenRouter()
    # Add mock accounts: one API (L1), one Playwright (L3)
    # Router should pick API first

@pytest.mark.asyncio
async def test_router_falls_back_on_depleted():
    router = VideoGenRouter()
    # Add mock accounts: one depleted API, one active OAuth
    # Router should skip depleted, pick OAuth

@pytest.mark.asyncio
async def test_router_respects_budget_mode():
    router = VideoGenRouter()
    # budget_mode=free should only pick L2/L3 accounts
```

**Step 3: Implement router logic**

```python
# core/videogen/router.py
# 1. Filter models capable of task (T2V/I2V, style)
# 2. Sort accounts: L1 → L2 → L3, then by credits remaining
# 3. Check credit sufficiency
# 4. Apply budget mode filter
# 5. Return ordered list of (account, adapter) tuples
# 6. Execute first, fallback to next on failure
```

**Step 4: Implement credit manager**

```python
# core/videogen/credit_manager.py
# - get_credit_snapshot() → formatted string for LLM context
# - deduct_credits(account_id, cost)
# - refresh_credits(account_id) → poll provider API
# - check_daily_budget() → enforce daily limit
# - get_cheapest_option(request) → estimate costs across all accounts
```

**Step 5: Implement account pool**

```python
# core/videogen/account_pool.py
# - load_accounts() → from DB
# - get_adapter(account) → instantiate correct adapter class
# - health_check(account) → verify account is working
# - mark_depleted(account_id)
# - mark_rate_limited(account_id, retry_after)
```

**Step 6: Run all tests, commit**

```bash
pytest tests/core/videogen/ -v
git add .
git commit -m "feat: add smart video gen router with credit manager and account pool"
```

---

## Phase 4: Clip Engine

### Task 14: YouTube Video Downloader (yt-dlp)

**Files:**
- Create: `core/engines/__init__.py`
- Create: `core/engines/clip_engine.py`
- Test: `tests/core/engines/test_clip_engine.py`

**Step 1: Write test for video info extraction (no download)**

```python
# tests/core/engines/test_clip_engine.py
import pytest
from core.engines.clip_engine import ClipEngine

@pytest.mark.asyncio
async def test_extract_video_info():
    engine = ClipEngine()
    # Use a known short public domain video URL for testing
    info = await engine.get_video_info("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert info["title"]
    assert info["duration"] > 0
```

**Step 2: Implement ClipEngine with yt-dlp**

```python
# core/engines/clip_engine.py
# - get_video_info(url) → metadata without downloading
# - download_video(url, output_dir) → full video file path
# - download_segment(url, start, end, output_dir) → clipped segment
# - extract_audio(video_path) → audio file for Whisper
```

Use `yt_dlp` Python API (not CLI) for better error handling.

**Step 3: Run test, commit**

```bash
pytest tests/core/engines/test_clip_engine.py -v
git add .
git commit -m "feat: add ClipEngine with yt-dlp video download and info extraction"
```

---

### Task 15: Live Stream Capture (streamlink + VidGear)

**Files:**
- Create: `core/engines/live_capture.py`
- Test: `tests/core/engines/test_live_capture.py`

**Step 1: Write test for capture config**

```python
# tests/core/engines/test_live_capture.py
from core.engines.live_capture import LiveCapture

def test_live_capture_config():
    capture = LiveCapture(
        buffer_minutes=5,
        output_dir="/tmp/arka/live"
    )
    assert capture.buffer_minutes == 5
```

**Step 2: Implement LiveCapture**

```python
# core/engines/live_capture.py
# - start_capture(url) → begin buffering live stream via streamlink
# - stop_capture() → stop and save buffer
# - get_buffer_segment(start_offset, duration) → extract segment from buffer
# Uses VidGear CamGear for frame-level access if needed
# Uses streamlink for HLS segment capture
```

**Step 3: Run tests, commit**

```bash
pytest tests/core/engines/test_live_capture.py -v
git add .
git commit -m "feat: add LiveCapture with streamlink + VidGear for real-time stream clipping"
```

---

### Task 16: FFmpeg Editor (crop, transitions, captions)

**Files:**
- Create: `core/engines/editor.py`
- Test: `tests/core/engines/test_editor.py`

**Step 1: Write test for vertical crop**

```python
# tests/core/engines/test_editor.py
import pytest
from core.engines.editor import VideoEditor

def test_crop_command_generates_correct_filter():
    editor = VideoEditor()
    cmd = editor._build_crop_filter(1920, 1080, "9:16")
    # Should crop 1920x1080 to 607x1080 (9:16 center crop)
    assert "crop=" in cmd
```

**Step 2: Implement VideoEditor**

```python
# core/engines/editor.py
# - crop_vertical(input, output, aspect="9:16") → 9:16 center crop
# - add_subtitles(input, output, srt_path) → burn-in captions
# - add_transition(inputs[], output, type="crossfade", duration=0.5)
# - add_watermark(input, output, watermark_path)
# - add_audio_track(input, output, audio_path)
# - trim(input, output, start, duration) → cut segment
# All use ffmpeg-python library
```

**Step 3: Run tests, commit**

```bash
pytest tests/core/engines/test_editor.py -v
git add .
git commit -m "feat: add VideoEditor with ffmpeg crop, transitions, captions, watermark"
```

---

### Task 17: Video Composer (Segment Stitching)

**Files:**
- Create: `core/engines/composer.py`
- Test: `tests/core/engines/test_composer.py`

**Step 1: Write test for composition recipe**

```python
# tests/core/engines/test_composer.py
from core.engines.composer import VideoComposer

def test_compose_recipe_10s():
    composer = VideoComposer()
    recipe = composer.build_recipe(target_duration=10, segment_duration=5)
    assert len(recipe) == 2
    assert sum(s["duration"] for s in recipe) == 10

def test_compose_recipe_30s_mixed():
    composer = VideoComposer()
    recipe = composer.build_recipe(target_duration=30, segment_duration=5)
    assert len(recipe) == 6
    assert sum(s["duration"] for s in recipe) == 30
```

**Step 2: Implement VideoComposer**

```python
# core/engines/composer.py
# - build_recipe(target_duration, segment_duration=5) → list of segments
# - compose(segments: list[SegmentFile], output_path, transitions=True) → final video
# - compose_mixed(ai_segments, clip_segments, output_path) → mix AI + YouTube clips
# Uses VideoEditor internally for transitions and final assembly
```

**Step 3: Run tests, commit**

```bash
pytest tests/core/engines/test_composer.py -v
git add .
git commit -m "feat: add VideoComposer for segment stitching with recipe system"
```

---

## Phase 5: Agent Orchestrator

### Task 18: LiteLLM Brain

**Files:**
- Create: `core/agent/__init__.py`
- Create: `core/agent/brain.py`
- Test: `tests/core/agent/test_brain.py`

**Step 1: Write test for model routing per task type**

```python
# tests/core/agent/test_brain.py
from core.agent.brain import Brain

def test_brain_selects_model_for_task():
    brain = Brain()
    model = brain.get_model_for_task("script_writing")
    assert model in ["claude-sonnet-4-6", "gpt-4o"]

    model = brain.get_model_for_task("trend_analysis")
    assert model in ["gemini-2.0-flash", "gpt-4o-mini"]
```

**Step 2: Implement Brain with LiteLLM**

```python
# core/agent/brain.py
# - get_model_for_task(task_type) → select best model
# - complete(prompt, task_type, context=None) → LLM response
# - complete_with_tools(prompt, tools, task_type) → tool-use response
# Task types: script_writing, caption_generation, trend_analysis,
#             clip_selection, decision_making, hashtag_generation
# Uses litellm.acompletion() for async calls
```

**Step 3: Run tests, commit**

```bash
pytest tests/core/agent/test_brain.py -v
git add .
git commit -m "feat: add LiteLLM Brain with task-based model routing"
```

---

### Task 19: Agent Memory Manager

**Files:**
- Create: `core/agent/memory.py`
- Test: `tests/core/agent/test_memory.py`

**Step 1: Write test for memory CRUD**

```python
# tests/core/agent/test_memory.py
import pytest
from core.agent.memory import MemoryManager

@pytest.mark.asyncio
async def test_memory_store_and_retrieve():
    mgr = MemoryManager()
    await mgr.store("niche:gaming:top_hashtag", "#gaming #esports", context="playbook")
    value = await mgr.retrieve("niche:gaming:top_hashtag")
    assert value == "#gaming #esports"

@pytest.mark.asyncio
async def test_memory_short_term_expires():
    mgr = MemoryManager()
    await mgr.store_short_term("current_job", "job-123", ttl=1)
    # After TTL, should return None
```

**Step 2: Implement MemoryManager**

```python
# core/agent/memory.py
# Short-term: Redis with TTL
# Long-term: PostgreSQL agent_memory table
# Knowledge: Read/write Markdown files in config/prompts/
# - store(key, value, context) → long-term
# - store_short_term(key, value, ttl) → Redis
# - retrieve(key) → search both stores
# - get_context_for_task(task_type, niche_id) → assembled context string
```

**Step 3: Run tests, commit**

```bash
pytest tests/core/agent/test_memory.py -v
git add .
git commit -m "feat: add MemoryManager with short-term Redis and long-term PostgreSQL"
```

---

### Task 20: ReAct Agent Orchestrator

**Files:**
- Create: `core/agent/orchestrator.py`
- Create: `core/agent/tools.py`
- Test: `tests/core/agent/test_orchestrator.py`

**Step 1: Write test for orchestrator loop**

```python
# tests/core/agent/test_orchestrator.py
import pytest
from core.agent.orchestrator import AgentOrchestrator

@pytest.mark.asyncio
async def test_orchestrator_plans_clip_job():
    orch = AgentOrchestrator()
    plan = await orch.plan_task({
        "type": "clip_video",
        "source_url": "https://youtube.com/watch?v=test",
        "niche": "gaming",
        "target_duration": 30,
    })
    assert plan["steps"]  # Should have a list of planned steps
    assert any("download" in s["action"] for s in plan["steps"])
```

**Step 2: Implement ReAct loop**

```python
# core/agent/orchestrator.py
# ReAct pattern: Reason → Act → Observe → Repeat
# - plan_task(task) → generate step-by-step plan via LLM
# - execute_task(task) → run through plan, calling tools
# - _reason(observation) → LLM decides next action
# - _act(action) → dispatch to appropriate engine/worker
# - _observe(result) → format result for next reasoning step

# core/agent/tools.py
# Tool definitions that the agent can call:
# - clip_video(url, start, end)
# - generate_video(prompt, model, duration)
# - publish_content(content_id, platform, account_id)
# - analyze_trends(niche, platform)
# - get_credit_snapshot()
# - search_youtube(query)
```

**Step 3: Run tests, commit**

```bash
pytest tests/core/agent/test_orchestrator.py -v
git add .
git commit -m "feat: add ReAct agent orchestrator with tool dispatch"
```

---

### Task 21: Heartbeat System

**Files:**
- Create: `core/agent/heartbeat.py`
- Create: `config/HEARTBEAT.md`
- Test: `tests/core/agent/test_heartbeat.py`

**Step 1: Write test for heartbeat check**

```python
# tests/core/agent/test_heartbeat.py
from core.agent.heartbeat import HeartbeatChecker

def test_parse_heartbeat_checklist():
    checker = HeartbeatChecker()
    items = checker.parse_checklist("config/HEARTBEAT.md")
    assert len(items) > 0
    assert any("pending clips" in item.lower() for item in items)
```

**Step 2: Create HEARTBEAT.md**

```markdown
# Arka Heartbeat Checklist

- [ ] Check pending clips to publish
- [ ] Check failed jobs to retry
- [ ] Check new trending topics per niche
- [ ] Check account health (bans, rate limits)
- [ ] Prune 30-day old post metrics
- [ ] Check watchlist channels for new uploads
- [ ] Check watchlist channels for live streams
- [ ] Check video gen account credits (alert if low)
- [ ] Check daily budget status
```

**Step 3: Implement HeartbeatChecker**

```python
# core/agent/heartbeat.py
# - parse_checklist(path) → list of items
# - run_heartbeat() → for each item, ask LLM "does this need attention?"
# - execute_heartbeat_action(item, context) → take action if needed
# Runs every 30 minutes via Celery Beat
```

**Step 4: Run tests, commit**

```bash
pytest tests/core/agent/test_heartbeat.py -v
git add .
git commit -m "feat: add heartbeat system with HEARTBEAT.md checklist"
```

---

## Phase 6: Publishing Engine

### Task 22: Base Publisher + YouTube Publisher

**Files:**
- Create: `core/publishers/__init__.py`
- Create: `core/publishers/base.py`
- Create: `core/publishers/youtube.py`
- Test: `tests/core/publishers/test_youtube.py`

**Step 1: Write test for publisher interface**

**Step 2: Implement BasePublisher ABC**

```python
# core/publishers/base.py
# - publish(video_path, caption, hashtags, account) → post_id
# - check_status(post_id) → status
# - delete_post(post_id)
# - get_metrics(post_id) → views, likes, comments
```

**Step 3: Implement YouTubePublisher using YouTube Data API v3**

**Step 4: Run tests, commit**

```bash
pytest tests/core/publishers/ -v
git add .
git commit -m "feat: add BasePublisher and YouTube publisher via Data API v3"
```

---

### Task 23: TikTok Publisher (Playwright)

**Files:**
- Create: `core/publishers/tiktok.py`
- Test: `tests/core/publishers/test_tiktok.py`

**Step 1-4:** Implement TikTok publisher using Playwright browser automation. Login flow, upload video, add caption + hashtags, publish. Handle rate limits and session management.

**Commit:** `"feat: add TikTok publisher via Playwright browser automation"`

---

### Task 24: Instagram Publisher

**Files:**
- Create: `core/publishers/instagram.py`
- Test: `tests/core/publishers/test_instagram.py`

Instagram Graph API for Reels publishing, with Playwright fallback.

**Commit:** `"feat: add Instagram Reels publisher (Graph API + Playwright fallback)"`

---

### Task 25: Facebook Publisher

**Files:**
- Create: `core/publishers/facebook.py`
- Test: `tests/core/publishers/test_facebook.py`

Facebook Graph API for Reels.

**Commit:** `"feat: add Facebook Reels publisher via Graph API"`

---

## Phase 7: Analytics & Learning

### Task 26: Performance Tracker (30-day)

**Files:**
- Create: `core/analyzers/__init__.py`
- Create: `core/analyzers/performance.py`
- Test: `tests/core/analyzers/test_performance.py`

**Step 1: Write test for metric scraping**

```python
# tests/core/analyzers/test_performance.py
from core.analyzers.performance import PerformanceTracker

def test_should_prune_old_metrics():
    tracker = PerformanceTracker()
    from datetime import datetime, timedelta
    old_date = datetime.utcnow() - timedelta(days=31)
    assert tracker.should_prune(old_date) is True
    assert tracker.should_prune(datetime.utcnow()) is False
```

**Step 2: Implement PerformanceTracker**

```python
# core/analyzers/performance.py
# - scrape_metrics(post_id, platform) → {views, likes, comments, shares}
# - track_post(post_id) → add to tracking queue
# - prune_old_metrics() → delete metrics older than 30 days
# - aggregate_to_playbook(niche_id) → compute insights before pruning
```

**Commit:** `"feat: add PerformanceTracker with 30-day metric lifecycle"`

---

### Task 27: Trend Analyzer

**Files:**
- Create: `core/analyzers/trend_analyzer.py`
- Test: `tests/core/analyzers/test_trend_analyzer.py`

```python
# core/analyzers/trend_analyzer.py
# - scrape_trending(platform, country) → list of trending hashtags/topics
# - compute_velocity(hashtag, timeframe) → velocity score
# - detect_emerging_trends(niche_id) → new trends not in playbook yet
# Uses Playwright for scraping TikTok/YouTube trending pages
```

**Commit:** `"feat: add TrendAnalyzer with velocity scoring and emerging trend detection"`

---

### Task 28: Niche Playbook Builder (Learning Engine)

**Files:**
- Create: `core/analyzers/learning.py`
- Test: `tests/core/analyzers/test_learning.py`

```python
# core/analyzers/learning.py
# - update_playbook(niche_id, platform) → recompute from recent metrics
# - get_playbook_context(niche_id) → formatted string for LLM
# - get_best_hashtags(niche_id, platform, n=10) → top performing
# - get_best_posting_times(niche_id, platform) → hours with best engagement
# - get_content_type_scores(niche_id) → clip vs ai_generated performance
```

**Commit:** `"feat: add NichePlaybook builder with self-learning from post metrics"`

---

## Phase 8: Content Discovery

### Task 29: Channel Watchlist Monitor

**Files:**
- Create: `core/analyzers/discovery.py`
- Test: `tests/core/analyzers/test_discovery.py`

```python
# core/analyzers/discovery.py
# - check_watchlist(niche_id) → list of new videos from watched channels
# - check_rss_feeds(channel_ids) → parse YouTube RSS, no API quota
# - check_live_streams(channel_ids) → detect active live streams
# - check_youtube_api(query, niche_keywords) → search trending in niche
```

**Commit:** `"feat: add content discovery with watchlist monitor and RSS feed polling"`

---

### Task 30: YouTube PubSubHubbub Integration

**Files:**
- Create: `apps/api/src/routers/webhooks.py`
- Modify: `apps/api/src/main.py`

Subscribe to YouTube push notifications for watched channels. Receive webhook callbacks when channels upload new videos or go live.

**Commit:** `"feat: add YouTube PubSubHubbub webhook for real-time channel updates"`

---

### Task 31: Trending Scraper (Playwright)

**Files:**
- Create: `core/analyzers/trending_scraper.py`

Playwright-based scraping of:
- YouTube Trending page (by country)
- TikTok trending hashtags page
- TikTok discover page per niche

**Commit:** `"feat: add Playwright-based trending scraper for YouTube and TikTok"`

---

## Phase 9: Celery Workers & Cron

### Task 32: Celery App Configuration

**Files:**
- Create: `core/workers/__init__.py`
- Create: `core/workers/celery_app.py`

```python
# core/workers/celery_app.py
from celery import Celery
from shared.config import settings

celery_app = Celery("arka")
celery_app.config_from_object({
    "broker_url": settings.REDIS_URL,
    "result_backend": settings.REDIS_URL,
    "task_queues": {
        "clip": {"exchange": "clip"},
        "videogen": {"exchange": "videogen"},
        "publish": {"exchange": "publish"},
        "analytics": {"exchange": "analytics"},
    },
})
```

**Commit:** `"feat: configure Celery app with dedicated queues per worker type"`

---

### Task 33: Task Workers (clip, videogen, publish, analytics)

**Files:**
- Create: `core/workers/clip_worker.py`
- Create: `core/workers/videogen_worker.py`
- Create: `core/workers/publish_worker.py`
- Create: `core/workers/analytics_worker.py`
- Test: `tests/core/workers/test_workers.py`

Each worker is a Celery task that:
1. Receives job parameters from queue
2. Updates job status in DB
3. Calls the appropriate engine
4. Stores results
5. Publishes WebSocket event

**Commit:** `"feat: add Celery workers for clip, videogen, publish, analytics queues"`

---

### Task 34: Celery Beat Scheduler + Heartbeat Cron

**Files:**
- Create: `core/workers/scheduler.py`

```python
# core/workers/scheduler.py
celery_app.conf.beat_schedule = {
    "heartbeat-30min": {
        "task": "core.workers.analytics_worker.run_heartbeat",
        "schedule": crontab(minute="*/30"),
    },
    "trend-analysis-1h": {
        "task": "core.workers.analytics_worker.analyze_trends",
        "schedule": crontab(minute=0),  # every hour
    },
    "performance-scrape-6h": {
        "task": "core.workers.analytics_worker.scrape_performance",
        "schedule": crontab(minute=0, hour="*/6"),
    },
    "credit-check-1h": {
        "task": "core.workers.videogen_worker.check_all_credits",
        "schedule": crontab(minute=30),  # every hour at :30
    },
    "prune-old-metrics-daily": {
        "task": "core.workers.analytics_worker.prune_old_metrics",
        "schedule": crontab(minute=0, hour=3),  # 3 AM daily
    },
}
```

**Commit:** `"feat: add Celery Beat scheduler with heartbeat, trend, credit, prune crons"`

---

## Phase 10: Next.js Dashboard

### Task 35: Initialize Next.js + shadcn/ui

**Files:**
- Create: `apps/dashboard/` (via `create-next-app`)
- Setup: Tailwind CSS, shadcn/ui, Recharts

```bash
cd apps/dashboard
npx create-next-app@latest . --typescript --tailwind --app --src-dir
npx shadcn@latest init
npx shadcn@latest add button card input table tabs dialog badge
npm install recharts axios
```

**Commit:** `"feat: initialize Next.js 14 dashboard with shadcn/ui and Recharts"`

---

### Task 36: Dashboard Layout + Auth Page

**Files:**
- Create: `apps/dashboard/src/app/layout.tsx`
- Create: `apps/dashboard/src/app/(auth)/login/page.tsx`
- Create: `apps/dashboard/src/app/(dashboard)/layout.tsx`
- Create: `apps/dashboard/src/lib/api.ts` (axios client)

Sidebar navigation: Dashboard, Accounts, Niches, Scheduler, Analytics, Video Gen, Settings.

**Commit:** `"feat: add dashboard layout with sidebar navigation and login page"`

---

### Task 37: Social Media Account Management Pages

**Files:**
- Create: `apps/dashboard/src/app/(dashboard)/accounts/page.tsx`
- Create: `apps/dashboard/src/app/(dashboard)/accounts/[id]/page.tsx`

CRUD UI for social media publishing accounts. Table view, add/edit dialogs, platform badges.

**Commit:** `"feat: add social media account management pages"`

---

### Task 38: Video Gen Account Management + Credit Dashboard

**Files:**
- Create: `apps/dashboard/src/app/(dashboard)/videogen/page.tsx`
- Create: `apps/dashboard/src/app/(dashboard)/videogen/accounts/page.tsx`
- Create: `apps/dashboard/src/components/credit-overview.tsx`

Table of all video gen accounts across providers/layers. Credit overview cards with color-coded status (green/yellow/red). Daily budget gauge. Usage log table.

**Commit:** `"feat: add video gen account management with credit dashboard"`

---

### Task 39: Niche Configuration + Scheduler Pages

**Files:**
- Create: `apps/dashboard/src/app/(dashboard)/niches/page.tsx`
- Create: `apps/dashboard/src/app/(dashboard)/scheduler/page.tsx`

Niche config: watchlist channels, keywords, posting schedule. Scheduler: cron job overview, next runs, manual triggers.

**Commit:** `"feat: add niche configuration and scheduler management pages"`

---

### Task 40: Analytics Dashboard + Job Monitor

**Files:**
- Create: `apps/dashboard/src/app/(dashboard)/analytics/page.tsx`
- Create: `apps/dashboard/src/app/(dashboard)/dashboard/page.tsx`
- Create: `apps/dashboard/src/components/job-feed.tsx`

Main dashboard: real-time job feed (via WebSocket), recent posts, credit summary.
Analytics: Recharts graphs for engagement over time, top hashtags, best posting times, niche playbook insights.

**Commit:** `"feat: add analytics dashboard with Recharts graphs and real-time job feed"`

---

## Phase 11: Integration & E2E

### Task 41: Full Pipeline Integration Test

**Files:**
- Create: `tests/integration/test_full_pipeline.py`

End-to-end test: Create niche config → Add video gen account → Submit clip job → Verify clip created → Submit publish job → Verify published.

Use mocked external APIs (yt-dlp, fal.ai, Playwright) but real PostgreSQL + Redis.

**Commit:** `"test: add full pipeline integration test with mocked externals"`

---

### Task 42: Docker Compose Production Config

**Files:**
- Create: `docker-compose.prod.yml`
- Create: `nginx.conf` (reverse proxy)

Production overrides: no port exposure except nginx, volume mounts for persistent data, restart policies, resource limits.

**Commit:** `"feat: add production Docker Compose config with nginx reverse proxy"`

---

### Task 43: Documentation + First Run Guide

**Files:**
- Create: `README.md`

Quick start guide:
1. `cp .env.example .env` → fill API keys
2. `docker compose up -d` → start all services
3. Open `http://localhost:3000` → dashboard
4. Add video gen accounts → add social media accounts → configure niche → go

**Commit:** `"docs: add README with quick start guide"`

---

## Summary

**Total: 43 tasks across 11 phases.**

Phase execution order is strict — each phase builds on the previous. Within a phase, tasks are mostly sequential but some can be parallelized (noted where applicable).

**Parallel opportunities:**
- Tasks 10-12 (adapters) can be done in parallel
- Tasks 22-25 (publishers) can be done in parallel
- Tasks 26-28 (analytics) can be done in parallel
- Tasks 36-40 (dashboard pages) can be done in parallel
