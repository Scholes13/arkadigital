# Arka — AI-Powered Short-Form Video Automation

Arka is a fully automated content pipeline that discovers trending topics, generates short-form videos (clips + AI-generated), publishes to YouTube/TikTok/Instagram/Facebook, tracks performance, and self-learns to improve over time.

## Architecture

```
┌─────────────┐    ┌──────────────┐    ┌─────────────┐
│  Dashboard   │───▶│   FastAPI    │───▶│  PostgreSQL │
│  (Next.js)   │    │   Backend    │    └─────────────┘
└─────────────┘    └──────┬───────┘
                          │
                   ┌──────▼───────┐    ┌─────────────┐
                   │    Redis     │───▶│   Celery     │
                   │  (Broker)    │    │   Workers    │
                   └──────────────┘    └──────┬───────┘
                                              │
                   ┌──────────────────────────▼──────┐
                   │         Core Engines             │
                   │  ClipEngine │ Editor │ Composer  │
                   │  Brain │ Memory │ Orchestrator   │
                   │  Publishers │ Analyzers          │
                   └─────────────────────────────────┘
```

## Quick Start

### 1. Clone & configure environment

```bash
git clone https://github.com/your-org/arka.git
cd arka
cp .env.example .env
```

Edit `.env` and fill in your API keys:

```env
# Required
DATABASE_URL=postgresql://arka:arka@postgres:5432/arka
REDIS_URL=redis://redis:6379/0
ENCRYPTION_KEY=your-32-byte-fernet-key

# LLM Providers (at least one)
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
GOOGLE_API_KEY=AI...

# Video Gen (at least one)
FAL_API_KEY=fal-...
REPLICATE_API_TOKEN=r8-...

# Object Storage
S3_ENDPOINT=http://minio:9000
S3_ACCESS_KEY=minioadmin
S3_SECRET_KEY=minioadmin
S3_BUCKET=arka-videos
```

### 2. Start all services

```bash
# Development
docker compose up -d

# Production (with nginx reverse proxy)
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

### 3. Open the dashboard

- **Development:** http://localhost:3000
- **Production:** http://localhost (port 80 via nginx)
- **API docs:** http://localhost:8000/docs

### 4. Set up your first niche

1. **Add video gen accounts** — Go to *Videogen → Accounts* and add your fal.ai or Replicate API keys
2. **Add social media accounts** — Go to *Accounts* and connect your YouTube/TikTok/Instagram/Facebook accounts
3. **Configure a niche** — Go to *Niches* and create a niche (e.g., "Gaming Highlights") with keywords and watchlist channels
4. **Start the scheduler** — Jobs will run automatically based on the configured beat schedule

## Project Structure

```
arka/
├── apps/
│   ├── api/                # FastAPI backend
│   │   ├── src/
│   │   │   ├── main.py     # App entrypoint
│   │   │   ├── models/     # SQLAlchemy models
│   │   │   ├── routers/    # API route handlers
│   │   │   ├── schemas/    # Pydantic schemas
│   │   │   └── websocket/  # Real-time job feed
│   │   ├── alembic/        # Database migrations
│   │   └── Dockerfile
│   └── dashboard/          # Next.js 14 dashboard
│       ├── src/app/        # App Router pages
│       ├── src/components/ # Shared UI components
│       ├── src/lib/        # API client
│       └── Dockerfile
├── core/
│   ├── agent/              # AI orchestrator
│   │   ├── brain.py        # LiteLLM task-aware routing
│   │   ├── memory.py       # Short-term + long-term memory
│   │   ├── orchestrator.py # ReAct loop
│   │   ├── heartbeat.py    # System health checks
│   │   └── tools.py        # Tool definitions
│   ├── engines/            # Video processing
│   │   ├── clip_engine.py  # yt-dlp video downloader
│   │   ├── editor.py       # FFmpeg video editor
│   │   └── composer.py     # Recipe-based composition
│   ├── publishers/         # Multi-platform publishing
│   │   ├── youtube.py      # YouTube Data API v3
│   │   ├── tiktok.py       # Playwright automation
│   │   ├── instagram.py    # Graph API + fallback
│   │   └── facebook.py     # Graph API
│   ├── analyzers/          # Analytics & learning
│   │   ├── performance.py  # Post metrics tracking
│   │   ├── trend_analyzer.py # Trend detection
│   │   ├── learning.py     # Niche playbook builder
│   │   ├── discovery.py    # Content watchlist
│   │   └── trending_scraper.py # Playwright trending
│   └── workers/            # Celery tasks
│       ├── celery_app.py   # App config + queues
│       ├── clip_worker.py  # Clip extraction task
│       ├── videogen_worker.py # AI video gen task
│       ├── publish_worker.py  # Publishing task
│       ├── analytics_worker.py # Metrics task
│       └── scheduler.py    # Beat schedule
├── shared/                 # Shared utilities
│   ├── config.py           # Settings (pydantic-settings)
│   ├── encryption.py       # Fernet encryption
│   ├── redis_client.py     # Redis connection
│   ├── storage.py          # S3/MinIO storage
│   └── db/                 # Database session
├── tests/                  # Test suite (560+ tests)
│   ├── api/                # API tests
│   ├── shared/             # Shared tests
│   └── integration/        # Full pipeline tests
├── config/
│   └── HEARTBEAT.md        # 9-item health checklist
├── docker-compose.yml      # Development compose
├── docker-compose.prod.yml # Production overrides
├── nginx.conf              # Reverse proxy config
└── pyproject.toml          # Python project config
```

## Development

### Prerequisites

- Python 3.13+
- [Bun](https://bun.sh) (for dashboard)
- Docker & Docker Compose

### Local setup (without Docker)

```bash
# Backend
python -m venv .venv
source .venv/bin/activate  # or .venv\Scripts\activate on Windows
pip install -e ".[dev]"

# Dashboard
cd apps/dashboard
bun install
bun dev
```

### Running tests

```bash
# All tests
pytest -v

# Specific phase
pytest tests/api/ -v
pytest tests/integration/ -v

# With coverage
pytest --cov=core --cov=apps --cov=shared -v
```

### Database migrations

```bash
cd apps/api
alembic upgrade head        # Apply migrations
alembic revision --autogenerate -m "description"  # Create migration
```

## Celery Workers

| Queue       | Worker           | Tasks                        |
|-------------|------------------|------------------------------|
| `clip`      | worker-clip      | Video clipping via yt-dlp    |
| `videogen`  | worker-video     | AI video generation          |
| `publish`   | worker-publish   | Multi-platform publishing    |
| `analytics` | worker-analytics | Metrics scraping, trends     |

### Beat Schedule

| Task                | Interval     | Description                    |
|---------------------|-------------|--------------------------------|
| Heartbeat           | Every 30min | Run 9-item health checklist    |
| Trend Analysis      | Every 1h    | Scrape trending topics         |
| Performance Scrape  | Every 6h    | Update post metrics            |
| Credit Check        | Every 1h    | Check video gen credits        |
| Prune Old Metrics   | Daily 3 AM  | Remove metrics older than 30d  |

## API Endpoints

| Method | Path                     | Description                 |
|--------|--------------------------|-----------------------------|
| GET    | `/accounts`              | List social media accounts  |
| POST   | `/accounts`              | Create account              |
| GET    | `/videogen/accounts`     | List video gen accounts     |
| POST   | `/videogen/accounts`     | Create video gen account    |
| GET    | `/niches`                | List niches                 |
| POST   | `/niches`                | Create niche                |
| GET    | `/jobs`                  | List jobs                   |
| POST   | `/jobs`                  | Submit job                  |
| GET    | `/analytics/summary`     | Platform analytics summary  |
| GET    | `/settings`              | Get system settings         |
| PUT    | `/settings`              | Update settings             |
| WS     | `/ws/jobs`               | Real-time job feed          |

## License

Proprietary — All rights reserved.
