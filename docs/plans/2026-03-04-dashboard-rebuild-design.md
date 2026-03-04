# Arka Dashboard — Modern SaaS Enterprise Rebuild

**Date**: 2026-03-04
**Status**: Approved
**Scope**: Full rebuild of all 8 FE pages + missing BE endpoints

---

## Problem Statement

The current FE dashboard is ~40% functional:
- 5 of 7 pages fetch from non-existent API endpoints
- Missing create/edit flows for accounts
- Settings page doesn't expose OAuth, LLM routing, or budget config
- Data model mismatches between FE and BE schemas
- UI is basic — no loading states, no notifications, not responsive
- Backend has 7 rich core modules but FE only scratches the surface

---

## Tech Stack

| Layer | Choice | Reason |
|-------|--------|--------|
| Framework | Next.js 14 App Router | Already in project |
| UI Components | shadcn/ui (Radix + Tailwind) | Industry standard, Radix already installed |
| Styling | Tailwind CSS + CSS variables | Already configured |
| Fonts | Plus Jakarta Sans (body) + JetBrains Mono (data/code) | Modern SaaS aesthetic |
| Data Fetching | SWR | Caching, revalidation, real-time mutations |
| Forms | React Hook Form + Zod | Type-safe validation |
| Charts | Recharts | Already in dependencies |
| Notifications | Sonner (shadcn toast) | Non-intrusive, stackable |
| Icons | Lucide React | Already installed |
| Real-time | WebSocket (existing /ws endpoint) | Job updates, credit changes |

---

## Design Direction

**Theme**: Dark-first minimal (Vercel/Linear/Raycast inspired)

### Color System (CSS Variables)
```
--background:    #09090b  (zinc-950)
--surface:       #18181b  (zinc-900)
--card:          #18181b  (zinc-900)
--border:        #27272a  (zinc-800)
--muted:         #a1a1aa  (zinc-400)
--muted-fg:      #71717a  (zinc-500)
--foreground:    #fafafa  (zinc-50)
--primary:       #3b82f6  (blue-500)
--primary-fg:    #ffffff
--success:       #22c55e  (green-500)
--warning:       #f59e0b  (amber-500)
--destructive:   #ef4444  (red-500)
--accent:        #6366f1  (indigo-500)
```

### Typography
- **Headings**: Plus Jakarta Sans, 700/800 weight
- **Body**: Plus Jakarta Sans, 400/500 weight
- **Data/Code**: JetBrains Mono, 400 weight
- **Scale**: text-xs (12px) → text-4xl (36px)

### Layout
- Collapsible sidebar (icon-only mode, 64px collapsed / 240px expanded)
- Top header with breadcrumbs, global search, notification bell, user avatar
- Content area: max-w-7xl, consistent p-6 spacing, card-based sections
- All tables responsive with horizontal scroll on mobile

---

## Page Specifications

### 1. Dashboard (Overview)
**Route**: `/dashboard`
**Data**: Aggregate from existing endpoints

| Section | Source | Details |
|---------|--------|---------|
| Stat Cards (6) | `/accounts`, `/jobs`, `/videogen/accounts`, `/analytics/metrics` | Total Accounts, Active Jobs, Videos Generated, Total Views, Credit Balance, Trending Count |
| Job Activity Chart | `/jobs` (filtered by date) | Recharts area chart, 7d/30d toggle |
| Credit Usage | `/videogen/accounts` | Donut chart per provider |
| Live Job Feed | WebSocket `jobs` channel | Real-time status updates, last 20 events |
| Trending Hashtags | `/analytics/trending` | Top 10, velocity badges, platform icons |

### 2. Accounts (Social Media)
**Route**: `/accounts`, `/accounts/[id]`
**Endpoints**: CRUD `/api/v1/accounts`

- **List**: Data table with Platform (icon + name), Username, Niche (badge), Status (badge), Created date, Actions
- **Add/Edit**: Sheet drawer — Platform select, Username, Credentials (password input), Niche dropdown (fetched from `/niches`), Status toggle
- **Detail** `/accounts/[id]`: Info card, linked jobs table, post metrics if available
- **Delete**: Confirmation dialog with account name

### 3. Niches
**Route**: `/niches`
**Endpoints**: CRUD `/api/v1/niches`

- **Grid display**: Cards with name, keyword tags, watchlist channel count, account count
- **Create/Edit Dialog**: Name input, Keywords (tag input with add/remove), Watchlist Channels (url input list), Posting Schedule (JSON or simple day/time selector), Settings (collapsible JSON editor)
- **Delete**: Confirmation dialog

### 4. Video Generation
**Route**: `/videogen`, `/videogen/accounts`
**Endpoints**: `/api/v1/videogen/accounts`, `/api/v1/videogen/accounts/{id}/credits`

**Tabs**:
- **Overview**: Provider summary cards — icon, name, active account count, total credits, status indicator
- **Accounts**: Full data table — Provider, Account Name, Access Layer (API/OAuth/Playwright badge), Account Type, Quality Tier, Credits (balance bar), Daily Usage (progress bar), Priority, Status, Actions
- **Add/Edit Sheet**: Provider select (9 providers), Access Layer, Account Type, Account Name, Credentials, Models Available (multi-select), Quality Tier, Daily Limit, Monthly Limit, Subscription Plan, Priority

### 5. Jobs & Scheduler
**Route**: `/scheduler`
**Endpoints**: `/api/v1/jobs`

**Tabs**:
- **Active Jobs**: Live table with WebSocket — Type (CLIP/GENERATE/PUBLISH/ANALYZE badge), Status (animated: pending/processing/completed/failed), Progress indicator, Account, Niche, Source URL, Created time
- **Job History**: Filterable/searchable table, status filter, type filter, date range picker
- **Scheduled Tasks**: Display Celery beat schedule (hardcoded from config), status indicators

### 6. Analytics
**Route**: `/analytics`
**Endpoints**: `/api/v1/analytics/metrics`, `/analytics/playbooks`, `/analytics/trending`

- **Period tabs**: 7d / 30d / 90d
- **KPI cards**: Total Views, Avg Engagement Rate, Top Post, Top Platform
- **Views Chart**: Recharts area chart over time
- **Platform Breakdown**: Horizontal bar chart by platform
- **Niche Playbooks**: Expandable cards per niche — top hashtags (chips), best posting times (heatmap grid), caption patterns, content scores (radar chart)
- **Trending Table**: Hashtag, Platform, Niche, Velocity Score (gradient bar), Detected time

### 7. Settings
**Route**: `/settings`
**Endpoints**: `/api/v1/settings` (GET + new PUT)

**Vertical tabs**:
- **General**: App timezone, heartbeat interval, max concurrent jobs
- **LLM Configuration**: Provider tier list (Antigravity → Codex → Gemini → Paid), API keys (masked password fields), OAuth status indicators, quota thresholds
- **Video Generation**: Default budget mode (Premium/Standard/Budget/Free), daily spend limit, default quality tier, provider priority order
- **OAuth & Credentials**: Antigravity OAuth config (client ID/secret), Codex config, encryption key status
- **Storage**: MinIO endpoint display, bucket name, connection status

### 8. Login
**Route**: `/login`

- Centered card on dark gradient background
- Arka logo + tagline
- Email + Password fields with Zod validation
- Loading spinner on submit
- Error toast on failure
- Redirect to `/dashboard` on success

---

## Backend Changes

### New Endpoints Needed

1. **`GET /api/v1/dashboard/stats`** — Aggregated dashboard statistics
   - Returns: account_count, active_job_count, video_count, total_views, credit_balance, trending_count

2. **`GET /api/v1/settings/cron-jobs`** — List Celery beat schedules
   - Returns: list of {name, schedule, task_type, last_run, next_run, status}

3. **`PUT /api/v1/settings`** — Update application settings
   - Body: key-value settings to update

4. **`GET /api/v1/videogen/models`** — List model registry
   - Returns: list of {provider, model_name, modes, max_duration, resolution, quality_score, cost_per_second}

### Strategy
- Phase 1: FE aggregates from existing endpoints (ship fast)
- Phase 2: Add dedicated BE endpoints (optimization)

---

## Shared Components (shadcn/ui)

### Required Components
- Button, Input, Label, Select, Textarea
- Card, Badge, Avatar
- Dialog, Sheet (drawer), Tabs
- Table (data table with sorting)
- Dropdown Menu, Command (search)
- Tooltip, Popover
- Skeleton (loading states)
- Sonner (toast notifications)
- Form (react-hook-form integration)
- Separator, ScrollArea

### Custom Components
- **StatCard**: Icon + label + value + trend indicator
- **StatusBadge**: Colored badges for status values
- **PlatformIcon**: SVG icons for TikTok/YouTube/Instagram/Facebook
- **CreditBar**: Progress bar with color thresholds
- **LiveIndicator**: Pulsing dot for active connections

---

## File Structure

```
apps/dashboard/src/
├── app/
│   ├── layout.tsx              (root: fonts, theme, Sonner)
│   ├── page.tsx                (redirect to /dashboard)
│   ├── globals.css             (CSS variables, theme)
│   ├── (auth)/login/page.tsx
│   └── (dashboard)/
│       ├── layout.tsx          (sidebar + header)
│       ├── dashboard/page.tsx
│       ├── accounts/
│       │   ├── page.tsx        (list + add sheet)
│       │   └── [id]/page.tsx   (detail)
│       ├── niches/page.tsx
│       ├── videogen/
│       │   ├── page.tsx        (overview + tabs)
│       │   └── accounts/page.tsx
│       ├── scheduler/page.tsx
│       ├── analytics/page.tsx
│       └── settings/page.tsx
├── components/
│   ├── ui/                     (shadcn components)
│   ├── layout/
│   │   ├── sidebar.tsx
│   │   ├── header.tsx
│   │   └── breadcrumb.tsx
│   ├── dashboard/
│   │   ├── stat-card.tsx
│   │   ├── job-feed.tsx
│   │   ├── credit-chart.tsx
│   │   └── trending-list.tsx
│   ├── accounts/
│   │   ├── account-table.tsx
│   │   └── account-form.tsx
│   ├── niches/
│   │   ├── niche-grid.tsx
│   │   └── niche-form.tsx
│   ├── videogen/
│   │   ├── provider-cards.tsx
│   │   ├── account-table.tsx
│   │   └── account-form.tsx
│   ├── scheduler/
│   │   ├── job-table.tsx
│   │   └── cron-list.tsx
│   ├── analytics/
│   │   ├── kpi-cards.tsx
│   │   ├── views-chart.tsx
│   │   ├── playbook-card.tsx
│   │   └── trending-table.tsx
│   └── settings/
│       ├── general-tab.tsx
│       ├── llm-tab.tsx
│       ├── videogen-tab.tsx
│       ├── oauth-tab.tsx
│       └── storage-tab.tsx
├── lib/
│   ├── api.ts                  (axios instance + interceptors)
│   ├── fetcher.ts              (SWR fetcher)
│   ├── ws.ts                   (WebSocket client)
│   └── utils.ts                (cn, formatters)
├── hooks/
│   ├── use-accounts.ts         (SWR hooks)
│   ├── use-niches.ts
│   ├── use-jobs.ts
│   ├── use-videogen.ts
│   ├── use-analytics.ts
│   ├── use-settings.ts
│   └── use-websocket.ts
└── types/
    ├── account.ts
    ├── niche.ts
    ├── job.ts
    ├── videogen.ts
    ├── analytics.ts
    └── settings.ts
```

---

## Implementation Order

1. Foundation: fonts, theme, shadcn setup, globals.css, layout (sidebar + header)
2. Shared: types, API client, SWR hooks, WebSocket client
3. Dashboard page (overview, aggregated stats)
4. Accounts page (CRUD with proper forms)
5. Niches page (CRUD with tag inputs)
6. Video Generation pages (providers, accounts, credits)
7. Jobs & Scheduler page
8. Analytics page (charts, playbooks, trending)
9. Settings page (all config tabs)
10. Login page (polished)
11. BE: Add missing endpoints (dashboard/stats, settings CRUD, cron-jobs, models)
