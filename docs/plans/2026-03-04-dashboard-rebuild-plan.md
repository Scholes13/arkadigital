# Arka Dashboard Rebuild — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Rebuild the entire Arka dashboard as a modern dark-first SaaS enterprise UI using shadcn/ui, matching all backend capabilities.

**Architecture:** Next.js 14 App Router with shadcn/ui components, SWR for data fetching with caching/revalidation, WebSocket for real-time job/credit updates. Dark-first theme with Plus Jakarta Sans + JetBrains Mono fonts. All pages rebuilt with proper API integration matching existing backend endpoints.

**Tech Stack:** Next.js 14, shadcn/ui (Radix + Tailwind), SWR, React Hook Form + Zod, Recharts, Sonner, Lucide React, Plus Jakarta Sans, JetBrains Mono

**Design Doc:** `docs/plans/2026-03-04-dashboard-rebuild-design.md`

---

## Phase 1: Foundation

### Task 1: Install Dependencies

**Files:**
- Modify: `apps/dashboard/package.json`

**Step 1: Install new dependencies**

Run from `apps/dashboard/`:
```bash
cd apps/dashboard
bun add swr zod react-hook-form @hookform/resolvers sonner @radix-ui/react-label @radix-ui/react-select @radix-ui/react-dropdown-menu @radix-ui/react-separator @radix-ui/react-scroll-area @radix-ui/react-tooltip @radix-ui/react-popover @radix-ui/react-avatar @radix-ui/react-switch @radix-ui/react-progress @radix-ui/react-radio-group @radix-ui/react-accordion
```

**Step 2: Commit**
```bash
git add package.json bun.lock
git commit -m "deps: add shadcn/ui dependencies, SWR, zod, react-hook-form, sonner"
```

---

### Task 2: Theme & Font Setup

**Files:**
- Modify: `apps/dashboard/src/app/globals.css`
- Modify: `apps/dashboard/src/app/layout.tsx`
- Modify: `apps/dashboard/tailwind.config.js`

**Step 1: Replace globals.css with dark-first theme**

```css
@tailwind base;
@tailwind components;
@tailwind utilities;

@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500&display=swap');

@layer base {
  :root {
    --background: 240 10% 3.9%;
    --foreground: 0 0% 98%;
    --card: 240 10% 3.9%;
    --card-foreground: 0 0% 98%;
    --popover: 240 10% 3.9%;
    --popover-foreground: 0 0% 98%;
    --primary: 217.2 91.2% 59.8%;
    --primary-foreground: 0 0% 100%;
    --secondary: 240 3.7% 15.9%;
    --secondary-foreground: 0 0% 98%;
    --muted: 240 3.7% 15.9%;
    --muted-foreground: 240 5% 64.9%;
    --accent: 240 3.7% 15.9%;
    --accent-foreground: 0 0% 98%;
    --destructive: 0 62.8% 30.6%;
    --destructive-foreground: 0 0% 98%;
    --success: 142 76% 36%;
    --success-foreground: 0 0% 98%;
    --warning: 38 92% 50%;
    --warning-foreground: 0 0% 9%;
    --border: 240 3.7% 15.9%;
    --input: 240 3.7% 15.9%;
    --ring: 217.2 91.2% 59.8%;
    --radius: 0.5rem;
    --sidebar: 240 10% 5.5%;
    --sidebar-foreground: 240 5% 64.9%;
    --sidebar-border: 240 3.7% 15.9%;
    --sidebar-active: 217.2 91.2% 59.8%;
  }
}

@layer base {
  * {
    @apply border-border;
  }
  body {
    @apply bg-background text-foreground;
    font-family: 'Plus Jakarta Sans', system-ui, sans-serif;
  }
  code, .font-mono {
    font-family: 'JetBrains Mono', monospace;
  }
}

/* Scrollbar styling */
::-webkit-scrollbar {
  width: 6px;
  height: 6px;
}
::-webkit-scrollbar-track {
  background: transparent;
}
::-webkit-scrollbar-thumb {
  background: hsl(var(--border));
  border-radius: 3px;
}
::-webkit-scrollbar-thumb:hover {
  background: hsl(var(--muted-foreground));
}

/* Animations */
@keyframes pulse-dot {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.4; }
}
.animate-pulse-dot {
  animation: pulse-dot 2s ease-in-out infinite;
}
```

**Step 2: Update tailwind.config.js**

```javascript
/** @type {import('tailwindcss').Config} */
module.exports = {
  darkMode: "class",
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        border: "hsl(var(--border))",
        input: "hsl(var(--input))",
        ring: "hsl(var(--ring))",
        background: "hsl(var(--background))",
        foreground: "hsl(var(--foreground))",
        primary: {
          DEFAULT: "hsl(var(--primary))",
          foreground: "hsl(var(--primary-foreground))",
        },
        secondary: {
          DEFAULT: "hsl(var(--secondary))",
          foreground: "hsl(var(--secondary-foreground))",
        },
        destructive: {
          DEFAULT: "hsl(var(--destructive))",
          foreground: "hsl(var(--destructive-foreground))",
        },
        success: {
          DEFAULT: "hsl(var(--success))",
          foreground: "hsl(var(--success-foreground))",
        },
        warning: {
          DEFAULT: "hsl(var(--warning))",
          foreground: "hsl(var(--warning-foreground))",
        },
        muted: {
          DEFAULT: "hsl(var(--muted))",
          foreground: "hsl(var(--muted-foreground))",
        },
        accent: {
          DEFAULT: "hsl(var(--accent))",
          foreground: "hsl(var(--accent-foreground))",
        },
        popover: {
          DEFAULT: "hsl(var(--popover))",
          foreground: "hsl(var(--popover-foreground))",
        },
        card: {
          DEFAULT: "hsl(var(--card))",
          foreground: "hsl(var(--card-foreground))",
        },
        sidebar: {
          DEFAULT: "hsl(var(--sidebar))",
          foreground: "hsl(var(--sidebar-foreground))",
          border: "hsl(var(--sidebar-border))",
          active: "hsl(var(--sidebar-active))",
        },
      },
      borderRadius: {
        lg: "var(--radius)",
        md: "calc(var(--radius) - 2px)",
        sm: "calc(var(--radius) - 4px)",
      },
      fontFamily: {
        sans: ["'Plus Jakarta Sans'", "system-ui", "sans-serif"],
        mono: ["'JetBrains Mono'", "monospace"],
      },
    },
  },
  plugins: [require("tailwindcss-animate")],
};
```

**Step 3: Install tailwindcss-animate**

```bash
cd apps/dashboard && bun add -d tailwindcss-animate
```

**Step 4: Update root layout.tsx**

```tsx
import type { Metadata } from "next";
import { Toaster } from "sonner";
import "./globals.css";

export const metadata: Metadata = {
  title: "Arka Dashboard",
  description: "AI-powered social media automation platform",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-background text-foreground antialiased">
        {children}
        <Toaster
          theme="dark"
          position="bottom-right"
          toastOptions={{
            style: {
              background: "hsl(240 10% 3.9%)",
              border: "1px solid hsl(240 3.7% 15.9%)",
              color: "hsl(0 0% 98%)",
            },
          }}
        />
      </body>
    </html>
  );
}
```

**Step 5: Commit**
```bash
git add -A apps/dashboard/src/app/globals.css apps/dashboard/src/app/layout.tsx apps/dashboard/tailwind.config.js apps/dashboard/package.json apps/dashboard/bun.lock
git commit -m "feat: dark-first theme with Plus Jakarta Sans, shadcn color system"
```

---

### Task 3: Utility Functions & shadcn/ui Base Components

**Files:**
- Create: `apps/dashboard/src/lib/utils.ts`
- Create: `apps/dashboard/src/components/ui/button.tsx`
- Create: `apps/dashboard/src/components/ui/card.tsx`
- Create: `apps/dashboard/src/components/ui/badge.tsx`
- Create: `apps/dashboard/src/components/ui/input.tsx`
- Create: `apps/dashboard/src/components/ui/label.tsx`
- Create: `apps/dashboard/src/components/ui/select.tsx`
- Create: `apps/dashboard/src/components/ui/dialog.tsx`
- Create: `apps/dashboard/src/components/ui/sheet.tsx`
- Create: `apps/dashboard/src/components/ui/tabs.tsx`
- Create: `apps/dashboard/src/components/ui/table.tsx`
- Create: `apps/dashboard/src/components/ui/separator.tsx`
- Create: `apps/dashboard/src/components/ui/scroll-area.tsx`
- Create: `apps/dashboard/src/components/ui/tooltip.tsx`
- Create: `apps/dashboard/src/components/ui/dropdown-menu.tsx`
- Create: `apps/dashboard/src/components/ui/avatar.tsx`
- Create: `apps/dashboard/src/components/ui/switch.tsx`
- Create: `apps/dashboard/src/components/ui/progress.tsx`
- Create: `apps/dashboard/src/components/ui/skeleton.tsx`
- Create: `apps/dashboard/src/components/ui/textarea.tsx`
- Create: `apps/dashboard/src/components/ui/accordion.tsx`
- Create: `apps/dashboard/src/components/ui/form.tsx`
- Create: `apps/dashboard/src/components/ui/popover.tsx`
- Create: `apps/dashboard/src/components/ui/radio-group.tsx`

**Step 1: Create utils.ts**

```typescript
// apps/dashboard/src/lib/utils.ts
import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatNumber(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return n.toString();
}

export function formatCurrency(amount: number, unit = "usd"): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: unit.toUpperCase(),
    minimumFractionDigits: 2,
  }).format(amount);
}

export function formatDate(date: string | Date): string {
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  }).format(new Date(date));
}

export function formatDateTime(date: string | Date): string {
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(date));
}

export function formatRelativeTime(date: string | Date): string {
  const now = Date.now();
  const d = new Date(date).getTime();
  const diff = now - d;
  const minutes = Math.floor(diff / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return `${days}d ago`;
}
```

**Step 2: Create all shadcn/ui components**

Each component follows the standard shadcn/ui pattern. Use the canonical shadcn/ui source code from https://ui.shadcn.com. All components use `cn()` from `@/lib/utils`, Radix primitives, and `class-variance-authority`.

Key components to create (use standard shadcn/ui code exactly):
- `button.tsx` — variants: default, destructive, outline, secondary, ghost, link; sizes: default, sm, lg, icon
- `card.tsx` — Card, CardHeader, CardTitle, CardDescription, CardContent, CardFooter
- `badge.tsx` — variants: default, secondary, destructive, outline, success, warning
- `input.tsx` — standard with focus ring
- `label.tsx` — Radix label
- `select.tsx` — Radix select with trigger, content, item
- `dialog.tsx` — Radix dialog
- `sheet.tsx` — Radix dialog as side drawer (side variants: top, right, bottom, left)
- `tabs.tsx` — Radix tabs
- `table.tsx` — Table, TableHeader, TableBody, TableRow, TableHead, TableCell
- `separator.tsx` — Radix separator
- `scroll-area.tsx` — Radix scroll area
- `tooltip.tsx` — Radix tooltip
- `dropdown-menu.tsx` — Radix dropdown menu
- `avatar.tsx` — Radix avatar
- `switch.tsx` — Radix switch
- `progress.tsx` — Radix progress
- `skeleton.tsx` — animated placeholder div
- `textarea.tsx` — styled textarea
- `accordion.tsx` — Radix accordion
- `form.tsx` — React Hook Form + Radix label integration
- `popover.tsx` — Radix popover
- `radio-group.tsx` — Radix radio group

Add `success` and `warning` badge variants beyond the standard:
```tsx
// In badge.tsx, add to badgeVariants:
success: "border-transparent bg-success/20 text-success",
warning: "border-transparent bg-warning/20 text-warning",
```

**Step 3: Commit**
```bash
git add apps/dashboard/src/lib/utils.ts apps/dashboard/src/components/ui/
git commit -m "feat: add shadcn/ui components and utility functions"
```

---

### Task 4: TypeScript Type Definitions

**Files:**
- Create: `apps/dashboard/src/types/account.ts`
- Create: `apps/dashboard/src/types/niche.ts`
- Create: `apps/dashboard/src/types/job.ts`
- Create: `apps/dashboard/src/types/videogen.ts`
- Create: `apps/dashboard/src/types/analytics.ts`
- Create: `apps/dashboard/src/types/settings.ts`
- Create: `apps/dashboard/src/types/index.ts`

**Step 1: Create all types matching backend schemas exactly**

```typescript
// apps/dashboard/src/types/account.ts
export interface Account {
  id: number;
  platform: Platform;
  username: string;
  niche_id: number | null;
  status: string;
  created_at: string | null;
  updated_at: string | null;
}

export interface AccountCreate {
  platform: Platform;
  username: string;
  credentials: string;
  niche_id?: number | null;
  status?: string;
}

export interface AccountUpdate {
  platform?: Platform;
  username?: string;
  credentials?: string;
  niche_id?: number | null;
  status?: string;
}

export type Platform = "tiktok" | "youtube" | "instagram" | "facebook";

// apps/dashboard/src/types/niche.ts
export interface Niche {
  id: number;
  name: string;
  watchlist_channels: string[];
  keywords: string[];
  posting_schedule: Record<string, unknown>;
  settings: Record<string, unknown>;
  created_at: string | null;
  updated_at: string | null;
}

export interface NicheCreate {
  name: string;
  watchlist_channels?: string[];
  keywords?: string[];
  posting_schedule?: Record<string, unknown>;
  settings?: Record<string, unknown>;
}

export interface NicheUpdate {
  name?: string;
  watchlist_channels?: string[];
  keywords?: string[];
  posting_schedule?: Record<string, unknown>;
  settings?: Record<string, unknown>;
}

// apps/dashboard/src/types/job.ts
export type JobType = "clip" | "generate" | "publish" | "analyze";
export type JobStatus = "pending" | "processing" | "completed" | "failed";

export interface Job {
  id: number;
  type: JobType;
  status: JobStatus;
  niche_id: number | null;
  account_id: number | null;
  source_url: string | null;
  output_path: string | null;
  metadata: Record<string, unknown> | null;
  error_message: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface JobCreate {
  type: JobType;
  niche_id?: number | null;
  account_id?: number | null;
  source_url?: string | null;
  output_path?: string | null;
  metadata?: Record<string, unknown>;
}

// apps/dashboard/src/types/videogen.ts
export type VideoGenProvider = "kling" | "sora" | "veo" | "pika" | "runway" | "luma" | "seedance" | "wan" | "hailuo";
export type AccessLayer = "api" | "oauth" | "playwright";
export type AccountType = "api_key" | "api_ppu" | "api_byoa" | "oauth_sub" | "playwright_free" | "playwright_paid";
export type QualityTier = "premium" | "standard" | "budget";

export interface VideoGenAccount {
  id: number;
  provider: VideoGenProvider;
  aggregator: string | null;
  access_layer: AccessLayer;
  account_type: AccountType;
  account_name: string;
  credit_balance: number;
  credit_unit: string;
  daily_limit: number | null;
  daily_used: number;
  monthly_limit: number | null;
  monthly_used: number;
  subscription_plan: string | null;
  models_available: string[];
  quality_tier: QualityTier;
  priority: number;
  status: string;
  last_checked_at: string | null;
  created_at: string | null;
}

export interface VideoGenAccountCreate {
  provider: VideoGenProvider;
  aggregator?: string | null;
  access_layer: AccessLayer;
  account_type: AccountType;
  account_name: string;
  credentials: string;
  models_available?: string[];
  quality_tier?: QualityTier;
  daily_limit?: number | null;
  monthly_limit?: number | null;
  subscription_plan?: string | null;
  priority?: number;
}

export interface VideoGenAccountUpdate {
  account_name?: string;
  credentials?: string;
  models_available?: string[];
  quality_tier?: QualityTier;
  daily_limit?: number | null;
  monthly_limit?: number | null;
  subscription_plan?: string | null;
  priority?: number;
  status?: string;
}

// apps/dashboard/src/types/analytics.ts
export interface PostMetric {
  id: number;
  post_id: string;
  platform: string;
  account_id: number;
  views: number;
  likes: number;
  comments: number;
  shares: number;
  caption: string | null;
  hashtags: string[];
  posted_at: string | null;
  tracked_date: string;
  created_at: string | null;
}

export interface NichePlaybook {
  id: number;
  niche_id: number;
  platform: string;
  top_hashtags: string[];
  best_times: string[];
  caption_patterns: string[];
  content_scores: Record<string, number>;
  updated_at: string | null;
}

export interface Trending {
  id: number;
  platform: string;
  niche_id: number | null;
  hashtag: string;
  velocity_score: number;
  detected_at: string | null;
}

// apps/dashboard/src/types/settings.ts
export interface AppSettings {
  database_url?: string;
  redis_url?: string;
  minio_endpoint?: string;
  minio_bucket?: string;
  openai_api_key?: string;
  anthropic_api_key?: string;
  gemini_api_key?: string;
  antigravity_client_id?: string;
  codex_client_id?: string;
  fal_api_key?: string;
  piapi_api_key?: string;
  wavespeed_api_key?: string;
  credential_encryption_key?: string;
  [key: string]: unknown;
}

// apps/dashboard/src/types/index.ts
export * from "./account";
export * from "./niche";
export * from "./job";
export * from "./videogen";
export * from "./analytics";
export * from "./settings";
```

**Step 2: Commit**
```bash
git add apps/dashboard/src/types/
git commit -m "feat: add TypeScript types matching backend schemas"
```

---

### Task 5: API Client, SWR Hooks & WebSocket

**Files:**
- Modify: `apps/dashboard/src/lib/api.ts`
- Create: `apps/dashboard/src/lib/fetcher.ts`
- Create: `apps/dashboard/src/lib/ws.ts`
- Create: `apps/dashboard/src/hooks/use-accounts.ts`
- Create: `apps/dashboard/src/hooks/use-niches.ts`
- Create: `apps/dashboard/src/hooks/use-jobs.ts`
- Create: `apps/dashboard/src/hooks/use-videogen.ts`
- Create: `apps/dashboard/src/hooks/use-analytics.ts`
- Create: `apps/dashboard/src/hooks/use-settings.ts`
- Create: `apps/dashboard/src/hooks/use-websocket.ts`

**Step 1: Update api.ts**

Keep existing axios instance but update baseURL handling for Next.js rewrite:
```typescript
// apps/dashboard/src/lib/api.ts
import axios from "axios";

export const api = axios.create({
  baseURL: "/api/v1",
  headers: { "Content-Type": "application/json" },
});

api.interceptors.request.use((config) => {
  const token = typeof window !== "undefined" ? localStorage.getItem("token") : null;
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401 && typeof window !== "undefined") {
      localStorage.removeItem("token");
      window.location.href = "/login";
    }
    return Promise.reject(error);
  }
);
```

**Step 2: Create fetcher.ts for SWR**

```typescript
// apps/dashboard/src/lib/fetcher.ts
import { api } from "./api";

export const fetcher = (url: string) => api.get(url).then((res) => res.data);
```

**Step 3: Create ws.ts**

```typescript
// apps/dashboard/src/lib/ws.ts
type MessageHandler = (data: unknown) => void;

export class WebSocketClient {
  private ws: WebSocket | null = null;
  private handlers = new Map<string, Set<MessageHandler>>();
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private url: string;

  constructor(url: string) {
    this.url = url;
  }

  connect() {
    if (this.ws?.readyState === WebSocket.OPEN) return;

    const token = localStorage.getItem("token");
    const wsUrl = `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.host}/ws${token ? `?token=${token}` : ""}`;
    this.ws = new WebSocket(wsUrl);

    this.ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        const channel = msg.channel || msg.type;
        this.handlers.get(channel)?.forEach((fn) => fn(msg));
        this.handlers.get("*")?.forEach((fn) => fn(msg));
      } catch { /* ignore parse errors */ }
    };

    this.ws.onclose = () => {
      this.reconnectTimer = setTimeout(() => this.connect(), 3000);
    };

    this.ws.onerror = () => {
      this.ws?.close();
    };
  }

  subscribe(channel: string, handler: MessageHandler) {
    if (!this.handlers.has(channel)) {
      this.handlers.set(channel, new Set());
    }
    this.handlers.get(channel)!.add(handler);

    // Send subscribe message to backend
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: "subscribe", channel }));
    }

    return () => {
      this.handlers.get(channel)?.delete(handler);
      if (this.ws?.readyState === WebSocket.OPEN) {
        this.ws.send(JSON.stringify({ type: "unsubscribe", channel }));
      }
    };
  }

  disconnect() {
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    this.ws?.close();
    this.ws = null;
  }
}

let client: WebSocketClient | null = null;

export function getWSClient(): WebSocketClient {
  if (!client) {
    client = new WebSocketClient("/ws");
  }
  return client;
}
```

**Step 4: Create SWR hooks**

Each hook follows same pattern. Example for accounts:

```typescript
// apps/dashboard/src/hooks/use-accounts.ts
import useSWR from "swr";
import { fetcher } from "@/lib/fetcher";
import { api } from "@/lib/api";
import type { Account, AccountCreate, AccountUpdate } from "@/types";

export function useAccounts() {
  const { data, error, isLoading, mutate } = useSWR<Account[]>("/accounts", fetcher);
  return { accounts: data ?? [], error, isLoading, mutate };
}

export function useAccount(id: number | null) {
  const { data, error, isLoading, mutate } = useSWR<Account>(
    id ? `/accounts/${id}` : null, fetcher
  );
  return { account: data, error, isLoading, mutate };
}

export async function createAccount(data: AccountCreate) {
  const res = await api.post("/accounts", data);
  return res.data;
}

export async function updateAccount(id: number, data: AccountUpdate) {
  const res = await api.patch(`/accounts/${id}`, data);
  return res.data;
}

export async function deleteAccount(id: number) {
  await api.delete(`/accounts/${id}`);
}
```

Create equivalent hooks for: `use-niches.ts`, `use-jobs.ts`, `use-videogen.ts`, `use-analytics.ts`, `use-settings.ts`.

For analytics, the hook fetches from 3 endpoints:
```typescript
// apps/dashboard/src/hooks/use-analytics.ts
import useSWR from "swr";
import { fetcher } from "@/lib/fetcher";
import type { PostMetric, NichePlaybook, Trending } from "@/types";

export function useMetrics(accountId?: number) {
  const params = accountId ? `?account_id=${accountId}` : "";
  const { data, error, isLoading } = useSWR<PostMetric[]>(`/analytics/metrics${params}`, fetcher);
  return { metrics: data ?? [], error, isLoading };
}

export function usePlaybooks(nicheId?: number) {
  const params = nicheId ? `?niche_id=${nicheId}` : "";
  const { data, error, isLoading } = useSWR<NichePlaybook[]>(`/analytics/playbooks${params}`, fetcher);
  return { playbooks: data ?? [], error, isLoading };
}

export function useTrending(platform?: string) {
  const params = platform ? `?platform=${platform}` : "";
  const { data, error, isLoading } = useSWR<Trending[]>(`/analytics/trending${params}`, fetcher);
  return { trending: data ?? [], error, isLoading };
}
```

WebSocket hook:
```typescript
// apps/dashboard/src/hooks/use-websocket.ts
"use client";
import { useEffect, useRef, useCallback, useState } from "react";
import { getWSClient } from "@/lib/ws";

export function useWebSocket(channel: string) {
  const [messages, setMessages] = useState<unknown[]>([]);
  const clientRef = useRef(getWSClient());

  useEffect(() => {
    const client = clientRef.current;
    client.connect();

    const unsub = client.subscribe(channel, (msg) => {
      setMessages((prev) => [msg, ...prev].slice(0, 50));
    });

    return () => { unsub(); };
  }, [channel]);

  const clear = useCallback(() => setMessages([]), []);

  return { messages, clear };
}
```

**Step 5: Commit**
```bash
git add apps/dashboard/src/lib/ apps/dashboard/src/hooks/ apps/dashboard/src/types/
git commit -m "feat: add SWR hooks, WebSocket client, API fetcher, type definitions"
```

---

## Phase 2: Layout

### Task 6: Sidebar & Header

**Files:**
- Create: `apps/dashboard/src/components/layout/sidebar.tsx`
- Create: `apps/dashboard/src/components/layout/header.tsx`
- Modify: `apps/dashboard/src/app/(dashboard)/layout.tsx`

**Step 1: Create sidebar.tsx**

Build a collapsible sidebar with:
- Arka logo at top (text "ARKA" in bold + version badge)
- Nav groups: "Overview" (Dashboard), "Content" (Accounts, Niches, Video Gen), "Operations" (Jobs, Analytics), "System" (Settings)
- Each nav item: Lucide icon + label, active state with left border accent + bg highlight
- Collapse toggle button at bottom (ChevronLeft icon)
- Collapsed mode: 64px width, icon-only with tooltips
- Expanded mode: 240px width
- Logout button at bottom
- Use `usePathname()` for active detection
- Lucide icons: LayoutDashboard, Users, Target, Video, CalendarClock, BarChart3, Settings, LogOut, ChevronLeft, ChevronRight

**Step 2: Create header.tsx**

Build top header bar with:
- Breadcrumb (auto-generated from pathname)
- Right side: notification bell (Bell icon, static for now), user avatar dropdown (DropdownMenu with Settings link + Logout)
- Sticky top, border-bottom, backdrop-blur background

**Step 3: Replace dashboard layout.tsx**

```tsx
"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { Sidebar } from "@/components/layout/sidebar";
import { Header } from "@/components/layout/header";

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();

  useEffect(() => {
    const token = localStorage.getItem("token");
    if (!token) router.push("/login");
  }, [router]);

  return (
    <div className="flex h-screen overflow-hidden">
      <Sidebar />
      <div className="flex flex-1 flex-col overflow-hidden">
        <Header />
        <main className="flex-1 overflow-y-auto p-6">
          <div className="mx-auto max-w-7xl">{children}</div>
        </main>
      </div>
    </div>
  );
}
```

**Step 4: Commit**
```bash
git add apps/dashboard/src/components/layout/ apps/dashboard/src/app/\(dashboard\)/layout.tsx
git commit -m "feat: add collapsible sidebar and header with breadcrumbs"
```

---

## Phase 3: Pages (rebuild all 8)

### Task 7: Dashboard Page

**Files:**
- Rewrite: `apps/dashboard/src/app/(dashboard)/dashboard/page.tsx`
- Create: `apps/dashboard/src/components/dashboard/stat-card.tsx`
- Create: `apps/dashboard/src/components/dashboard/job-feed.tsx`
- Create: `apps/dashboard/src/components/dashboard/credit-chart.tsx`
- Create: `apps/dashboard/src/components/dashboard/trending-list.tsx`

**Implementation:**

- **StatCard component**: Card with icon (Lucide), label, value (large font-mono), trend arrow (optional). Color-coded icon backgrounds.
- **Page**: Fetches from multiple endpoints using SWR hooks, aggregates stats client-side:
  - `useAccounts()` → count for "Total Accounts"
  - `useJobs()` → filter active for "Active Jobs", filter completed type=generate for "Videos Generated"
  - `useVideoGenAccounts()` → sum credit_balance for "Credit Balance"
  - `useMetrics()` → sum views for "Total Views"
  - `useTrending()` → count for "Trending"
- **Job Feed**: Use `useWebSocket("jobs")` for real-time updates. Display as scrollable list with status badges (animated for processing), type icon, timestamp. Fallback to last 10 jobs from `useJobs()`.
- **Credit Chart**: Recharts PieChart/donut showing credit balance per provider (from videogen accounts grouped by provider).
- **Trending List**: Top 10 trending hashtags with velocity score as gradient bar, platform icon badge.
- **Layout**: CSS grid — 6 stat cards in 3x2, then 2-column for charts, then 2-column for feed + trending.
- **Loading state**: Skeleton components for each section.

**Step: Commit**
```bash
git commit -m "feat: rebuild dashboard page with stat cards, job feed, credit chart, trending"
```

---

### Task 8: Accounts Page

**Files:**
- Rewrite: `apps/dashboard/src/app/(dashboard)/accounts/page.tsx`
- Rewrite: `apps/dashboard/src/app/(dashboard)/accounts/[id]/page.tsx`
- Create: `apps/dashboard/src/components/accounts/account-table.tsx`
- Create: `apps/dashboard/src/components/accounts/account-form.tsx`
- Delete: `apps/dashboard/src/components/credit-overview.tsx` (will be rebuilt)

**Implementation:**

- **account-table.tsx**: shadcn Table component. Columns: Platform (icon + name), Username, Niche (badge with niche name from `useNiches()`), Status (Badge — active=success, inactive=destructive), Created (formatDate), Actions (DropdownMenu: Edit, Delete).
- **account-form.tsx**: Sheet (slide-in drawer). React Hook Form + Zod schema:
  ```typescript
  const accountSchema = z.object({
    platform: z.enum(["tiktok", "youtube", "instagram", "facebook"]),
    username: z.string().min(1, "Username is required"),
    credentials: z.string().min(1, "Credentials are required"),
    niche_id: z.number().nullable().optional(),
    status: z.string().default("active"),
  });
  ```
  - Platform: Select with platform icons
  - Username: Input
  - Credentials: Input type="password"
  - Niche: Select populated from `useNiches()`
  - Status: Switch (active/inactive)
  - Submit: `createAccount()` or `updateAccount()` then `mutate()` + toast
- **accounts/page.tsx**: Header with title + count badge + "Add Account" Button. Account table below. Sheet for add/edit.
- **accounts/[id]/page.tsx**: Card layout — account info (platform icon, username, status, niche, dates), linked jobs table (from `useJobs()` filtered by account_id), post metrics summary.
- **Delete flow**: Dialog confirmation with account username, then `deleteAccount()` + mutate + toast.

**Step: Commit**
```bash
git commit -m "feat: rebuild accounts page with CRUD, table, form sheet"
```

---

### Task 9: Niches Page

**Files:**
- Rewrite: `apps/dashboard/src/app/(dashboard)/niches/page.tsx`
- Create: `apps/dashboard/src/components/niches/niche-grid.tsx`
- Create: `apps/dashboard/src/components/niches/niche-form.tsx`

**Implementation:**

- **niche-grid.tsx**: CSS grid of Cards. Each card shows: Name (CardTitle), Keywords as Badge chips, Watchlist channel count, Account count (from accounts filtered by niche_id), Posting schedule summary. Card actions: Edit, Delete.
- **niche-form.tsx**: Dialog form with:
  - Name: Input
  - Keywords: Tag input — type + Enter to add, X to remove. Display as removable badges.
  - Watchlist Channels: Multi-line input, one URL per line
  - Posting Schedule: Simple JSON textarea (or day/time checkboxes if time permits)
  - Zod validation for name required
- **Page**: Header with "Niches" + "Create Niche" button. Grid below. Dialog for create/edit.
- **CRUD**: `useNiches()` hook, create/update/delete functions + mutate + toast.

**Step: Commit**
```bash
git commit -m "feat: rebuild niches page with grid cards, tag input, CRUD"
```

---

### Task 10: Video Generation Pages

**Files:**
- Rewrite: `apps/dashboard/src/app/(dashboard)/videogen/page.tsx`
- Rewrite: `apps/dashboard/src/app/(dashboard)/videogen/accounts/page.tsx`
- Create: `apps/dashboard/src/components/videogen/provider-cards.tsx`
- Create: `apps/dashboard/src/components/videogen/vg-account-table.tsx`
- Create: `apps/dashboard/src/components/videogen/vg-account-form.tsx`
- Create: `apps/dashboard/src/components/videogen/credit-bar.tsx`

**Implementation:**

- **videogen/page.tsx**: Tabs component with 2 tabs: "Overview" and "Accounts".
  - **Overview tab**: Provider summary cards in grid. Group videogen accounts by provider. Each card: Provider icon/name, # accounts, total credits, quality tier badges, status indicator (green dot if any active).
  - **Accounts tab**: Embed the accounts table component.

- **credit-bar.tsx**: Progress bar with color thresholds:
  - Green (>50% remaining)
  - Yellow (20-50%)
  - Red (<20%)
  - Show "used / limit" text in font-mono

- **vg-account-table.tsx**: Full data table with columns:
  - Provider (icon + name)
  - Account Name
  - Access Layer (Badge: API=blue, OAuth=purple, Playwright=orange)
  - Account Type (Badge)
  - Quality Tier (Badge: premium=gold, standard=default, budget=muted)
  - Credits (CreditBar component)
  - Daily Usage (CreditBar: daily_used / daily_limit)
  - Priority (number)
  - Status (Badge)
  - Actions (Edit, Delete, Check Credits)

- **vg-account-form.tsx**: Sheet form. Zod schema with all VideoGenAccountCreate fields:
  - Provider: Select (9 options)
  - Access Layer: RadioGroup (API / OAuth / Playwright)
  - Account Type: Select (6 options, filtered by access layer)
  - Account Name: Input
  - Credentials: Textarea (for API keys, OAuth tokens, etc.)
  - Models Available: Tag input (comma-separated)
  - Quality Tier: RadioGroup (Premium / Standard / Budget)
  - Daily Limit: Number input
  - Monthly Limit: Number input
  - Subscription Plan: Input (optional)
  - Priority: Number input (default 10)

- **Check Credits**: Fetch `/videogen/accounts/{id}/credits` and display in a popover.

**Step: Commit**
```bash
git commit -m "feat: rebuild videogen pages with provider overview, account management, credit bars"
```

---

### Task 11: Jobs & Scheduler Page

**Files:**
- Rewrite: `apps/dashboard/src/app/(dashboard)/scheduler/page.tsx`
- Create: `apps/dashboard/src/components/scheduler/job-table.tsx`
- Create: `apps/dashboard/src/components/scheduler/cron-list.tsx`

**Implementation:**

- **Page**: Tabs: "Active Jobs" | "Job History" | "Scheduled Tasks"

- **Active Jobs tab**:
  - Table filtered to status=pending|processing
  - WebSocket updates via `useWebSocket("jobs")`
  - Columns: ID, Type (Badge with color: clip=blue, generate=purple, publish=green, analyze=orange), Status (animated Badge — processing has pulse animation), Account, Niche, Source URL (truncated link), Created (relative time)
  - Auto-refresh via SWR revalidateOnFocus

- **Job History tab**:
  - Full job table with filters:
    - Status dropdown: All, Completed, Failed
    - Type dropdown: All, Clip, Generate, Publish, Analyze
  - Same columns plus: Error Message (tooltip on hover for failed), Output Path, Duration (calculated from created_at to updated_at)
  - Sorted by created_at descending

- **Scheduled Tasks tab** (cron-list.tsx):
  - Hardcoded display of Celery beat schedules (from scheduler.py):
    - Heartbeat Check — every 30 min
    - Trend Analysis — every 1 hour
    - Performance Scrape — every 6 hours
    - Credit Check — every 1 hour
    - Metrics Pruning — daily at 3 AM
  - Each row: Name, Schedule (cron expression in font-mono), Description, Status indicator
  - Note: "These are system-managed schedules" — read-only display

**Step: Commit**
```bash
git commit -m "feat: rebuild scheduler page with job tables, filters, cron display"
```

---

### Task 12: Analytics Page

**Files:**
- Rewrite: `apps/dashboard/src/app/(dashboard)/analytics/page.tsx`
- Create: `apps/dashboard/src/components/analytics/kpi-cards.tsx`
- Create: `apps/dashboard/src/components/analytics/views-chart.tsx`
- Create: `apps/dashboard/src/components/analytics/playbook-card.tsx`
- Create: `apps/dashboard/src/components/analytics/trending-table.tsx`

**Implementation:**

- **Page**: Period selector tabs (7d / 30d / 90d), then sections.

- **kpi-cards.tsx**: 4 StatCards computed from metrics data:
  - Total Views: sum all metrics.views
  - Engagement Rate: (likes + comments + shares) / views * 100
  - Top Platform: platform with highest total views
  - Total Posts: count of metrics

- **views-chart.tsx**: Recharts AreaChart:
  - X-axis: tracked_date
  - Y-axis: views
  - Area fill with gradient (blue-500 to transparent)
  - Tooltip showing date + views
  - Filter metrics by period (7d/30d/90d from today)
  - Group by date, sum views per day

- **Platform breakdown**: Recharts BarChart, horizontal bars per platform, colored by platform.

- **playbook-card.tsx**: Accordion of niche playbooks from `usePlaybooks()`.
  Each niche expands to show:
  - Top Hashtags: Badge chips
  - Best Posting Times: simple list
  - Caption Patterns: truncated list
  - Content Scores: key-value display

- **trending-table.tsx**: Table from `useTrending()`:
  - Hashtag (with # prefix)
  - Platform (Badge)
  - Niche (Badge, from niche_id lookup)
  - Velocity Score (Progress bar, normalized 0-100)
  - Detected (relative time)
  - Sorted by velocity_score descending

**Step: Commit**
```bash
git commit -m "feat: rebuild analytics page with charts, playbooks, trending table"
```

---

### Task 13: Settings Page

**Files:**
- Rewrite: `apps/dashboard/src/app/(dashboard)/settings/page.tsx`
- Create: `apps/dashboard/src/components/settings/general-tab.tsx`
- Create: `apps/dashboard/src/components/settings/llm-tab.tsx`
- Create: `apps/dashboard/src/components/settings/videogen-tab.tsx`
- Create: `apps/dashboard/src/components/settings/oauth-tab.tsx`
- Create: `apps/dashboard/src/components/settings/storage-tab.tsx`

**Implementation:**

- **Page**: Vertical Tabs layout (tabs on left, content on right).

- **general-tab.tsx**:
  - App info card (version, environment)
  - System settings: heartbeat interval, max concurrent jobs
  - Read from `useSettings()`, display current values
  - Note at top: "System configuration. Changes require restart."

- **llm-tab.tsx**:
  - LLM Provider tier list (read-only display):
    1. Antigravity (FREE — Google OAuth)
    2. Codex (FREE — ChatGPT OAuth)
    3. GitHub Copilot (FREE)
    4. Gemini (FREE — API key)
    5. OpenAI/Anthropic (PAID — API key)
  - API Key fields (masked): OpenAI, Anthropic, Gemini — show "Configured" badge if set in settings, else "Not Set"
  - Antigravity quota settings: threshold, daily call limit, cooldown

- **videogen-tab.tsx**:
  - Default budget mode: RadioGroup (Premium/Standard/Budget/Free)
  - Provider priority: numbered list of 9 providers
  - Daily spend limit: number input
  - Quality tier preference: RadioGroup

- **oauth-tab.tsx**:
  - Antigravity OAuth: Client ID (masked), Client Secret (masked), Status indicator
  - Codex OAuth: Client ID (masked), Status indicator
  - Credential encryption: status (key configured or not)

- **storage-tab.tsx**:
  - MinIO: Endpoint, Bucket name, Access Key (masked)
  - Connection status indicator
  - All read-only display from settings endpoint

**Step: Commit**
```bash
git commit -m "feat: rebuild settings page with vertical tabs, LLM config, OAuth, storage"
```

---

### Task 14: Login Page

**Files:**
- Rewrite: `apps/dashboard/src/app/(auth)/login/page.tsx`

**Implementation:**

- Centered card on full-dark background
- Arka logo text (large, bold, gradient text blue→indigo)
- Subtitle: "AI-powered content automation"
- Form: Email input + Password input + "Sign In" button
- Zod validation: email required, password required min 6
- Loading state: button disabled + spinner
- Error: toast notification
- Success: redirect to `/dashboard`, store token
- Link text: "Arka v0.1.0" at bottom in muted

**Step: Commit**
```bash
git commit -m "feat: rebuild login page with modern dark design"
```

---

## Phase 4: Backend Endpoints

### Task 15: Add Missing API Endpoints

**Files:**
- Create: `apps/api/src/routers/dashboard_router.py`
- Modify: `apps/api/src/routers/settings_router.py`
- Modify: `apps/api/src/main.py`

**Step 1: Create dashboard_router.py**

```python
# apps/api/src/routers/dashboard_router.py
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from apps.api.src.models.account import Account
from apps.api.src.models.job import Job
from apps.api.src.models.videogen_account import VideoGenAccount
from apps.api.src.models.post_metric import PostMetric
from apps.api.src.models.trending import Trending
from shared.db.session import get_session

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

@router.get("/stats")
async def get_dashboard_stats(db: AsyncSession = Depends(get_session)):
    account_count = (await db.execute(select(func.count(Account.id)))).scalar() or 0
    active_job_count = (await db.execute(
        select(func.count(Job.id)).where(Job.status.in_(["pending", "processing"]))
    )).scalar() or 0
    video_count = (await db.execute(
        select(func.count(Job.id)).where(Job.type == "generate", Job.status == "completed")
    )).scalar() or 0
    total_views = (await db.execute(select(func.coalesce(func.sum(PostMetric.views), 0)))).scalar() or 0
    credit_balance = (await db.execute(
        select(func.coalesce(func.sum(VideoGenAccount.credit_balance), 0))
    )).scalar() or 0
    trending_count = (await db.execute(select(func.count(Trending.id)))).scalar() or 0

    return {
        "account_count": account_count,
        "active_job_count": active_job_count,
        "video_count": video_count,
        "total_views": total_views,
        "credit_balance": round(credit_balance, 2),
        "trending_count": trending_count,
    }
```

**Step 2: Expand settings_router.py**

Add cron-jobs endpoint (read-only display of Celery beat schedule):

```python
# Add to apps/api/src/routers/settings_router.py

@router.get("/cron-jobs")
async def get_cron_jobs():
    """Return Celery beat schedule (read-only)."""
    return [
        {"name": "heartbeat-30min", "schedule": "*/30 * * * *", "task_type": "heartbeat", "description": "Health check cycle", "status": "active"},
        {"name": "trend-analysis-1h", "schedule": "0 * * * *", "task_type": "analyze", "description": "Analyze trending topics", "status": "active"},
        {"name": "performance-scrape-6h", "schedule": "0 */6 * * *", "task_type": "analyze", "description": "Scrape post performance metrics", "status": "active"},
        {"name": "credit-check-1h", "schedule": "30 * * * *", "task_type": "analyze", "description": "Check video gen credit balances", "status": "active"},
        {"name": "prune-old-metrics-daily", "schedule": "0 3 * * *", "task_type": "analyze", "description": "Remove metrics older than 30 days", "status": "active"},
    ]
```

**Step 3: Register dashboard router in main.py**

Add to `apps/api/src/main.py`:
```python
from apps.api.src.routers.dashboard_router import router as dashboard_router
app.include_router(dashboard_router, prefix="/api/v1")
```

**Step 4: Commit**
```bash
git add apps/api/src/routers/dashboard_router.py apps/api/src/routers/settings_router.py apps/api/src/main.py
git commit -m "feat: add dashboard stats and cron-jobs API endpoints"
```

---

## Phase 5: Final Polish

### Task 16: Docker Build & Verify

**Step 1: Rebuild dashboard container**
```bash
docker compose up -d --build dashboard
```

**Step 2: Check logs for build errors**
```bash
docker compose logs dashboard --tail 50
```

**Step 3: Verify all pages load**
- `http://localhost:3000` → redirects to `/dashboard`
- `/dashboard` → stat cards, job feed, charts
- `/accounts` → table with add button
- `/niches` → grid with create button
- `/videogen` → tabs with provider overview
- `/scheduler` → job tables with tabs
- `/analytics` → charts and playbooks
- `/settings` → vertical tabs with all config sections
- `/login` → centered card form

**Step 4: Commit**
```bash
git commit -m "feat: complete dashboard rebuild — modern SaaS enterprise UI"
```

---

## Implementation Notes

### Key Patterns
- Every page uses SWR hooks for data, not direct fetch calls
- Every mutation (create/update/delete) calls `mutate()` after success to refresh SWR cache
- Every mutation shows a Sonner toast on success/error
- Every page has Skeleton loading states
- Every form uses React Hook Form + Zod
- Every table supports horizontal scroll on mobile
- All colors use CSS variables via `hsl(var(--name))`
- Platform icons: use colored circles with first letter as fallback, or simple SVG icons

### Platform Colors
- TikTok: `#000000` (with white icon)
- YouTube: `#FF0000`
- Instagram: `#E4405F`
- Facebook: `#1877F2`

### Provider Icons
For video gen providers, use first-letter avatars with provider-specific colors:
- Kling: `#00D4AA`
- Sora: `#000000`
- Veo: `#4285F4`
- Runway: `#FFFFFF` (outline)
- Pika: `#FF6B35`
- Luma: `#7C3AED`
- Seedance: `#06B6D4`
- Wan: `#FF4500`
- Hailuo: `#F59E0B`
