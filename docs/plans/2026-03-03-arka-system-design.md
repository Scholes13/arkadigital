# Arka - Agentic Social Media Automation Platform

## Design Document
**Date:** 2026-03-03
**Status:** Approved

---

## 1. Vision

Arka is a semi-automated agentic software for social media automation. It uses LLMs (Claude, GPT, Gemini) as its "brain" to orchestrate content creation, video clipping, AI video generation, and multi-platform publishing — all running autonomously via scheduled cron jobs with self-learning capabilities.

**Goals:**
- Auto-clip YouTube videos (offline & live streams) into 10-60s shorts
- Generate AI videos via Text-to-Image-to-Video pipeline (fal.ai)
- Compose short segments (5s+5s+5s...) to save AI generation costs
- Self-learning from post performance (hashtags, captions, timing)
- Multi-account publishing to TikTok (primary), YouTube Shorts, Instagram Reels, Facebook
- Trending-aware content discovery per niche
- OpenClaw-inspired heartbeat/cron system with persistent memory

---

## 2. Architecture: Hybrid Monolith + Queue Workers

```
┌─────────────────────────────────────────────────────────────┐
│                    DOCKER COMPOSE                           │
│                                                             │
│  ┌────────────────────────────────────────────────────────┐ │
│  │                    ARKA CORE                           │ │
│  │  ┌──────────────┐   ┌──────────────┐                  │ │
│  │  │  Next.js 14   │   │  FastAPI     │                  │ │
│  │  │  Dashboard    │◄─►│  REST API    │                  │ │
│  │  │  + Playwright │   │  + WebSocket │                  │ │
│  │  └──────────────┘   └──────┬───────┘                  │ │
│  │                            │                           │ │
│  │  ┌─────────────────────────┴────────────────────────┐  │ │
│  │  │              AGENT ORCHESTRATOR                  │  │ │
│  │  │  ┌─────────┐  ┌──────────┐  ┌────────────────┐  │  │ │
│  │  │  │ LiteLLM │  │ Memory   │  │ Cron/Heartbeat │  │  │ │
│  │  │  │ Router  │  │ Manager  │  │ Scheduler      │  │  │ │
│  │  │  └─────────┘  └──────────┘  └────────────────┘  │  │ │
│  │  └──────────────────────────────────────────────────┘  │ │
│  └────────────────────────────────────────────────────────┘ │
│                            │ Celery + Redis Queue           │
│  ┌────────────────────────┴───────────────────────────────┐ │
│  │                   WORKER POOL                          │ │
│  │  ┌────────────┐ ┌────────────┐ ┌────────────────────┐ │ │
│  │  │ Clip       │ │ VideoGen   │ │ Publish            │ │ │
│  │  │ Worker     │ │ Worker     │ │ Worker             │ │ │
│  │  │ (yt-dlp +  │ │ (fal.ai)  │ │ (API + Playwright) │ │ │
│  │  │  ffmpeg)   │ │            │ │                    │ │ │
│  │  └────────────┘ └────────────┘ └────────────────────┘ │ │
│  │  ┌────────────┐ ┌────────────┐                        │ │
│  │  │ Trend      │ │ Content    │                        │ │
│  │  │ Analyzer   │ │ Generator  │                        │ │
│  │  │ Worker     │ │ Worker     │                        │ │
│  │  └────────────┘ └────────────┘                        │ │
│  └────────────────────────────────────────────────────────┘ │
│                                                             │
│  ┌──────────────┐  ┌───────┐  ┌────────────────────────┐  │
│  │ PostgreSQL   │  │ Redis │  │ MinIO (File Storage)   │  │
│  └──────────────┘  └───────┘  └────────────────────────┘  │
└─────────────────────────────────────────────────────────────┘
```

**Why Hybrid:**
- Simple enough for 1-5 accounts (initial scale)
- Background workers handle heavy video processing non-blocking
- Easy to evolve to microservices if scale grows
- Single Docker Compose deployment

---

## 3. Tech Stack

| Layer | Technology |
|-------|-----------|
| Dashboard | Next.js 14, Tailwind CSS, shadcn/ui, Recharts |
| API Server | FastAPI, WebSocket, Pydantic, SQLAlchemy |
| Agent Brain | LiteLLM (multi-model router: Claude/GPT/Gemini) |
| Auth for LLMs | API Keys (primary), OAuth where supported |
| Video Clipping | yt-dlp (offline/replay), streamlink + VidGear (live real-time) |
| AI Video Gen | Multi-provider: fal.ai, PiAPI, WaveSpeedAI, Replicate, + direct APIs |
| Video Editing | ffmpeg-python (crop, transitions, captions, compose) |
| Speech-to-Text | OpenAI Whisper (subtitles, transcript analysis) |
| Publishing | Official APIs (YouTube, FB/IG Graph) + Playwright (TikTok) |
| Task Queue | Celery + Redis |
| Database | PostgreSQL + Alembic migrations |
| Cache/Queue | Redis |
| File Storage | MinIO (S3-compatible, self-hosted) |
| Container | Docker + Docker Compose |

---

## 4. Agent System

### 4.1 Brain (LiteLLM Router)

LiteLLM routes requests to the best model per task:
- **Script writing / storytelling:** Claude or GPT-4 (best creative)
- **Hashtag/trend analysis:** Gemini (fast, cheap for analytics)
- **Caption generation:** Claude (concise, engaging)
- **Decision making:** GPT-4 or Claude (reasoning)

Auth: API key primary. OAuth where provider supports it.

### 4.2 Specialized Agents

| Agent | Responsibility |
|-------|---------------|
| Content Creator | Generate scripts, visual prompts, captions |
| Clip Selector | Analyze video transcripts, select best 10-60s segments |
| Publishing Agent | Pick timing, write captions+hashtags (from playbook), post |
| Analytics & Learning Agent | Track performance, build niche playbook, detect trends |
| Discovery Agent | Monitor watchlist channels, find trending content sources |

### 4.3 Memory System

| Type | Storage | Purpose |
|------|---------|---------|
| Short-term | Redis | Current job state, active sessions |
| Long-term | PostgreSQL | Account data, job history, metrics |
| Knowledge | Markdown/YAML files | Niche playbooks, prompt templates, HEARTBEAT.md |

### 4.4 Heartbeat & Cron (OpenClaw pattern)

```
Celery Beat schedules:
  Every 30min:  Heartbeat check (HEARTBEAT.md)
  Every 1h:     Trend analysis per niche
  Every 6h:     Performance metrics scrape
  Custom:       Per-account posting schedules
```

HEARTBEAT.md checklist:
- Check pending clips to publish
- Check failed jobs to retry
- Check new trending topics
- Check account health/bans
- Prune 30-day old metrics
- Check watchlist for new uploads/live streams

---

## 5. Core Modules

### 5.1 Clip Engine

**Offline/Replay videos:**
```
YouTube URL → yt-dlp download → Whisper transcript → LLM highlight detection → ffmpeg clip (10-60s, 9:16 crop) → MinIO
```

**Live streams (real-time):**
```
YouTube Live → streamlink + VidGear capture → 5-10min buffer → LLM analyze (chat spikes, emotional peaks) → ffmpeg clip → MinIO
```

### 5.2 AI Video Generation — Triple-Layer Multi-Account Router

#### 5.2.1 Provider Landscape (2026)

| Provider | Quality | Best For | API | OAuth | Playwright | Status |
|----------|---------|----------|-----|-------|------------|--------|
| **Kling 3.0** (Kuaishou) | Top-tier, 4K 60fps | Cinematic, T2V/I2V | Official + PiAPI + fal.ai | Google/Email | klingai.com | Active |
| **Sora 2** (OpenAI) | Top-tier | Premium quality | OpenAI Video API + fal.ai | OpenAI OAuth | sora.com | Active |
| **Veo 3.1** (Google) | Top-tier, 4K | Cinematic, long-form | Vertex AI + fal.ai | Google OAuth | videofx.google.com | Active (Gemini Advanced) |
| **Runway Gen-4** | High | Professional editing | Official + fal.ai | Google/Email | runwayml.com | Active |
| **Pika 2.2** | Good, fast | Short-form viral | fal.ai (official partner) | Google OAuth | pika.art | Active |
| **Luma Dream Machine** | Good | 3D-aware, motion natural | PiAPI (unofficial) + fal.ai | Google/Email | lumalabs.ai | Active |
| **Seedance 2.0** (ByteDance) | High | I2V, cinematic | PiAPI + WaveSpeed | - | Web UI | Active |
| **Wan 2.6** (Alibaba) | Good | Budget, open source | fal.ai + PiAPI | - | - | Active, **cheapest ~$0.05/s** |
| **Hailuo/MiniMax** | Decent | Budget, fast | Direct API + fal.ai | Email | hailuoai.video | Active |

Aggregator platforms:
- **fal.ai** — 600+ models, 30-50% cheaper, Pika official partner
- **PiAPI** — 300+ models, BYOA (Bring Your Own Account) support
- **WaveSpeedAI** — Exclusive ByteDance/Alibaba access, ultra-fast
- **ModelsLab** — 400+ models, unified billing
- **Replicate** — 200+ models, largest community

#### 5.2.2 Triple-Layer Access System

For each provider, three access methods in priority order:

```
LAYER 1: API (Fastest, most stable)
  → Official API or Aggregator API (fal.ai, PiAPI, WaveSpeed)
  → Uses API key + credit balance
  → Best for production workloads

LAYER 2: OAuth Web Login (Use subscription credits)
  → Headless browser authenticates via OAuth (Google, OpenAI, Email)
  → Gets session token, reuses until expired
  → Leverages monthly subscription credits (Pro/Plus plans)

LAYER 3: Playwright Full Automation (Last resort)
  → Full browser automation of web UI
  → Login → navigate → fill form → submit → download
  → Can use free tier accounts
  → Slower, fragile to UI changes, but $0 cost
```

#### 5.2.3 Multi-Account Router

Each provider can have multiple accounts across all layers:

```
Example account pool:
  PiAPI       × 5 accounts (API)         → $200 total credits
  PiAPI BYOA  × 3 accounts (API)         → dedicated Kling seats
  fal.ai      × 2 accounts (API)         → $240 total credits
  Runway      × 2 API + 3 OAuth (Pro)    → 900cr + unlimited std
  Sora        × 1 API + 2 OAuth (Plus)   → $80 + ~100 gen/mo
  Pika        × 1 OAuth (Pro) + 3 Free   → 2000cr + 30 daily
  Veo         × 1 API + 1 OAuth (Gemini+)→ $50 + limited/day
  Kling       × 1 API + 2 Free           → 200cr + 10 daily
  Hailuo      × 1 API + 1 Free           → $15 + 3 daily
```

**Smart Routing Logic:**
1. Filter models capable of the requested task (T2V, I2V, style)
2. Sort accounts: L1 first → L2 → L3; within same layer by credits remaining
3. Check credit sufficiency for estimated cost
4. Apply budget mode: premium → standard → budget → free
5. Execute with auto-fallback on failure to next account in queue

**Budget Modes:**
- `premium`: Best quality model via API (Kling 3.0, Sora 2)
- `standard`: Good quality, cost-efficient (Wan 2.6, Pika via API)
- `budget`: Cheapest API option (Hailuo, Wan 2.6)
- `free`: OAuth subscription credits or Playwright free tier only

#### 5.2.4 Credit-Aware Content Creator Agent

Before every content decision, the agent receives a credit snapshot:

```
Available budget:
  API total:     $315.00 across 10 accounts
  OAuth subs:    ~150 generations remaining this month
  Free tier:     ~43 daily generations available

Cost estimates for 30s video (6×5s segments):
  Premium (Kling 3.0 API):  ~$2.40
  Standard (Wan 2.6 API):   ~$1.50
  Budget (Hailuo API):      ~$0.30
  Free (Pika Free + Kling): $0.00

Daily budget: $25 spent / $50 limit
```

The agent uses this to decide:
- Which model/quality for each segment (hero shot vs B-roll)
- Whether to mix AI-generated + YouTube clips to save cost
- When to switch to budget/free mode if credits running low
- Alert user if all accounts approaching depletion

#### 5.2.5 Credit Monitor (Cron)

- Every 1h: poll each account's balance via API
- On job completion: deduct cost, log usage
- Threshold alerts: "low" at 20%, "depleted" at 0%
- Daily budget tracking with hard stop option
- Dashboard WebSocket notification on credit events

#### 5.2.6 Video Composer (Segment Stitching)

Generate short AI segments (1-2 per call, ~5s each) then compose:

**Composition recipes:**
```
10s = 5s + 5s
15s = 5s + 5s + 5s
30s = 5s×6 (or mix with clips)
60s = agent decides optimal mix
```

**Pipeline:**
```
LLM script → Video Gen Router (5s segments) → ffmpeg compose (transitions, audio, captions) → Final 10-60s short
```

**Benefits:**
- Cost efficient (5s generation much cheaper than 60s)
- Reusable segments across compositions
- Mix AI-generated + YouTube clips
- Different quality per segment (hero=premium, B-roll=budget)
- Crossfade/zoom transitions for seamless output

### 5.3 Publishing Engine

| Platform | Method | Fallback |
|----------|--------|----------|
| TikTok | Playwright (primary) | - |
| YouTube Shorts | YouTube Data API v3 | Playwright |
| Instagram Reels | Instagram Graph API | Playwright |
| Facebook Reels | Facebook Graph API | Playwright |

Multi-account: each account has separate credentials, rate-limit awareness, timezone-based scheduling.

### 5.4 Analytics & Learning Agent

**30-day tracking cycle:**
- Day 0: Post published, start tracking
- Day 1-30: Daily scrape views, likes, comments, shares
- Day 30: Aggregate insights into niche playbook → delete raw metrics

**Niche Playbook (permanent, evolving):**
- Top performing hashtags per niche/platform
- Best posting times by engagement
- Caption patterns that drive views
- Content types that trend (clip vs AI-generated)
- Emerging trend detection (velocity scoring)

**Learning loop:**
```
Post → Track 30 days → Analyze → Update Playbook → Inform next content creation
```

### 5.5 Content Source Discovery

**Sources:**
1. **Channel Watchlist** — user-configured channels per niche, auto-clip on new upload/live
2. **YouTube Data API v3** — search trending videos, monitor uploads, detect live streams
3. **YouTube RSS Feeds** — zero API quota polling every 15-30min
4. **Trending Scraper** (Playwright) — YouTube Trending, TikTok trending hashtags
5. **LLM Discovery** — agent suggests new sources based on niche + trend data

**Triggers:**
- Heartbeat cron (every 30min): check watchlist for new content
- YouTube PubSubHubbub push notifications (real-time)
- Channel goes LIVE event
- Trending topic velocity spike
- Manual trigger from Dashboard

---

## 6. Data Model (Key Tables)

```sql
-- Social media accounts (publishing)
accounts (id, platform, username, credentials_encrypted, niche_id, status)

-- Niche configuration
niches (id, name, watchlist_channels[], keywords[], posting_schedule, settings)

-- Content jobs
jobs (id, type, status, niche_id, account_id, source_url, output_path, metadata, created_at)

-- Post performance (auto-delete after 30 days)
post_metrics (id, post_id, platform, account_id, views, likes, comments, shares,
              caption, hashtags[], posted_at, tracked_date)

-- Niche playbook (permanent, evolving)
niche_playbook (id, niche_id, platform, top_hashtags[], best_times[],
                caption_patterns[], content_scores, updated_at)

-- Trending data
trending (id, platform, niche_id, hashtag, velocity_score, detected_at)

-- Agent memory
agent_memory (id, key, value, context, updated_at)

-- Cron jobs
cron_jobs (id, name, schedule, task_type, config, last_run, next_run, status)

-- ============================================================
-- VIDEO GEN MULTI-ACCOUNT MANAGEMENT
-- ============================================================

-- Video gen provider accounts (supports all 3 access layers)
videogen_accounts (
  id,
  provider,              -- 'kling', 'sora', 'veo', 'pika', 'runway', 'luma',
                         -- 'seedance', 'wan', 'hailuo'
  aggregator,            -- NULL (direct), 'piapi', 'fal', 'wavespeed', 'modelslab'
  access_layer,          -- 'api' (L1), 'oauth' (L2), 'playwright' (L3)
  account_type,          -- 'api_key', 'api_ppu', 'api_byoa', 'oauth_sub',
                         -- 'playwright_free', 'playwright_paid'
  account_name,          -- friendly display name
  credentials_encrypted, -- API key / OAuth token / login email+password
  session_data,          -- stored cookies/tokens for OAuth/Playwright sessions
  session_expires_at,    -- when to refresh session
  credit_balance,        -- current balance
  credit_unit,           -- 'usd', 'credits', 'generations', 'seconds', 'unlimited'
  daily_limit,           -- max usage per day
  daily_used,            -- usage today (reset at midnight)
  monthly_limit,         -- for subscription accounts
  monthly_used,          -- usage this month
  subscription_plan,     -- 'free', 'basic', 'pro', 'enterprise', NULL
  models_available[],    -- which models this account can access
  quality_tier,          -- 'premium', 'standard', 'budget'
  priority,              -- routing priority (lower number = preferred)
  status,                -- 'active', 'low', 'depleted', 'session_expired',
                         -- 'rate_limited', 'banned', 'disabled'
  last_checked_at,
  created_at
)

-- Provider model capabilities index (agent reference)
provider_models (
  id,
  provider,              -- 'kling', 'sora', etc.
  model_name,            -- 'kling_3.0', 'sora_2', 'pika_2.2', etc.
  supported_modes[],     -- ['t2v', 'i2v', 't2i2v']
  max_duration,          -- max seconds per generation
  max_resolution,        -- '4k', '1080p', '720p'
  quality_score,         -- 1-10
  cost_per_second,       -- estimated average in USD
  best_for[],            -- ['cinematic', 'viral', 'fast_motion', 'talking_head']
  access_layers[],       -- ['api', 'oauth', 'playwright']
  web_url,               -- for playwright automation
  oauth_provider,        -- 'google', 'email', 'openai', NULL
  updated_at
)

-- Video gen credit usage log
videogen_usage_log (
  id, account_id, model_used, job_id,
  cost, duration_seconds, status,
  created_at
)

-- Daily/monthly budget tracking
videogen_budgets (
  id, date, budget_total, budget_spent, budget_remaining,
  alerts_sent
)
```

---

## 7. Project Structure

```
arka/
├── docker-compose.yml
├── .env.example
├── Makefile
│
├── apps/
│   ├── dashboard/              # Next.js 14 Web Dashboard
│   │   ├── src/app/            # App router pages
│   │   ├── src/components/     # UI components (shadcn/ui)
│   │   ├── src/lib/            # API client, utils
│   │   ├── package.json
│   │   └── Dockerfile
│   │
│   └── api/                    # FastAPI Backend
│       ├── src/main.py
│       ├── src/models/         # SQLAlchemy models
│       ├── src/schemas/        # Pydantic schemas
│       ├── src/routers/        # API endpoints
│       ├── src/services/       # Business logic
│       ├── src/websocket/      # Real-time updates
│       ├── requirements.txt
│       └── Dockerfile
│
├── core/                       # Arka Agent Core (Python)
│   ├── agent/
│   │   ├── orchestrator.py     # ReAct agent loop
│   │   ├── brain.py            # LiteLLM router
│   │   ├── memory.py           # Memory manager
│   │   └── heartbeat.py        # Heartbeat system
│   ├── engines/
│   │   ├── clip_engine.py      # yt-dlp + streamlink + ffmpeg
│   │   ├── live_capture.py     # VidGear real-time live
│   │   ├── composer.py         # Segment stitching (5s+5s+5s)
│   │   └── editor.py           # ffmpeg editing
│   ├── videogen/               # AI Video Gen Multi-Account Router
│   │   ├── router.py           # Smart routing engine (L1→L2→L3)
│   │   ├── credit_manager.py   # Credit tracking & budget enforcement
│   │   ├── account_pool.py     # Multi-account registry & health checks
│   │   ├── adapters/
│   │   │   ├── base.py         # BaseAdapter (generate, check_credits, download)
│   │   │   ├── fal_adapter.py  # fal.ai (Kling, Sora, Veo, Wan, Pika)
│   │   │   ├── piapi_adapter.py # PiAPI (PPU + BYOA)
│   │   │   ├── wavespeed_adapter.py # WaveSpeedAI
│   │   │   ├── runway_adapter.py    # Runway direct API
│   │   │   ├── sora_adapter.py      # OpenAI Video API direct
│   │   │   ├── veo_adapter.py       # Google Vertex AI direct
│   │   │   ├── hailuo_adapter.py    # Hailuo/MiniMax direct
│   │   │   └── playwright_adapter.py # Generic Playwright automation (L3)
│   │   └── oauth/
│   │       ├── base.py         # OAuth session manager
│   │       ├── google_oauth.py # Google OAuth flow (Pika, Kling, Veo, Runway)
│   │       ├── openai_oauth.py # OpenAI OAuth flow (Sora)
│   │       └── email_login.py  # Email/password login flow
│   ├── publishers/
│   │   ├── base.py
│   │   ├── tiktok.py           # Playwright
│   │   ├── youtube.py          # YouTube Data API
│   │   ├── instagram.py        # Graph API + Playwright
│   │   └── facebook.py         # Graph API
│   ├── analyzers/
│   │   ├── trend_analyzer.py
│   │   ├── performance.py      # 30-day tracker
│   │   ├── learning.py         # Playbook builder
│   │   └── discovery.py        # Content source finder
│   └── workers/
│       ├── clip_worker.py
│       ├── videogen_worker.py
│       ├── publish_worker.py
│       ├── analytics_worker.py
│       └── scheduler.py        # Celery Beat
│
├── shared/
│   ├── db/postgres.py
│   ├── db/migrations/          # Alembic
│   ├── redis_client.py
│   ├── storage.py              # MinIO/S3
│   └── utils.py
│
├── config/
│   ├── HEARTBEAT.md
│   └── prompts/                # LLM prompt templates
│
└── tests/
```

---

## 8. Docker Compose Services

```yaml
services:
  dashboard:        # Next.js 14 (port 3000)
  api:              # FastAPI (port 8000)
  worker-clip:      # Celery: clipping jobs
  worker-video:     # Celery: AI video generation
  worker-publish:   # Celery: publishing
  worker-analytics: # Celery: metrics scraping
  scheduler:        # Celery Beat
  postgres:         # PostgreSQL 16
  redis:            # Redis 7
  minio:            # MinIO (S3-compatible storage)
```

---

## 9. Key Design Decisions

1. **Triple-Layer video gen access (API → OAuth → Playwright)** — maximize account utilization, never blocked by a single access method.
2. **Multi-account router with credit awareness** — agent knows exact credit state, routes to best account, auto-fallback on depletion.
3. **Multi-aggregator support (fal.ai + PiAPI + WaveSpeed + direct)** — no vendor lock-in, best price per model.
4. **PiAPI BYOA support** — connect your own subscription accounts for reliable high-volume generation.
5. **Segment composition (5s+5s+5s)** — cost-efficient AI video generation, reusable segments, mixed quality per segment.
6. **yt-dlp + streamlink + VidGear combo** — yt-dlp for offline, streamlink+VidGear for live real-time.
7. **LiteLLM router for LLM brain** — best model per task, multi-provider resilience.
8. **OpenClaw-inspired heartbeat** — proactive agent behavior via HEARTBEAT.md checklist.
9. **30-day metrics → playbook pattern** — self-learning without unbounded data growth.
10. **Official API + Playwright fallback for publishing** — stable where possible, browser automation where needed.
11. **Docker-first** — portable between local dev and VPS production.

---

## 10. References

- [AutoClipper](https://github.com/VadlapatiKarthik/autoclipper) — FastAPI+Celery clip automation
- [ShortGPT](https://github.com/RayVentura/ShortGPT) — AI shorts framework
- [TikTok Agent](https://github.com/mohammedelahmar/tiktok-agent) — Viral clip extraction
- [OpenClaw](https://github.com/openclaw/openclaw) — Agentic AI with memory+cron
- [fal.ai](https://fal.ai) — Unified AI video generation API (600+ models)
- [PiAPI](https://piapi.ai) — Aggregator with BYOA support
- [WaveSpeedAI](https://wavespeed.ai) — Exclusive ByteDance/Alibaba models
- [ModelsLab](https://modelslab.com) — 400+ models unified API
- [VidGear](https://pypi.org/project/vidgear/) — Real-time video capture
- [streamlink](https://streamlink.github.io/) — Live stream capture
