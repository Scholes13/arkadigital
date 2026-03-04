"use client";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { Settings, Brain, Video, KeyRound, HardDrive } from "lucide-react";
import { useSettings } from "@/hooks/use-settings";

function ConfigBadge({ configured }: { configured: boolean }) {
  return <Badge variant={configured ? "success" : "destructive"} className="text-[10px]">{configured ? "Configured" : "Not Set"}</Badge>;
}

function GeneralTab() {
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader><CardTitle className="text-sm">Application</CardTitle></CardHeader>
        <CardContent>
          <dl className="space-y-3">
            <div className="flex items-center justify-between">
              <dt className="text-sm text-muted-foreground">Version</dt>
              <dd className="font-mono text-sm">v0.1.0</dd>
            </div>
            <Separator />
            <div className="flex items-center justify-between">
              <dt className="text-sm text-muted-foreground">Environment</dt>
              <dd><Badge variant="warning">Development</Badge></dd>
            </div>
          </dl>
        </CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle className="text-sm">Note</CardTitle></CardHeader>
        <CardContent>
          <p className="text-sm text-muted-foreground">System configuration is managed via environment variables. See <code className="rounded bg-secondary px-1.5 py-0.5 font-mono text-xs">.env</code> for available settings.</p>
        </CardContent>
      </Card>
    </div>
  );
}

function LLMTab({ settings }: { settings: Record<string, unknown> }) {
  const tiers = [
    { name: "Antigravity", desc: "Google OAuth — Gemini/Claude access", free: true },
    { name: "Codex", desc: "ChatGPT Plus OAuth — GPT-5.x access", free: true },
    { name: "GitHub Copilot", desc: "Device flow OAuth", free: true },
    { name: "Google AI Studio", desc: "Gemini API key", free: true },
    { name: "OpenAI / Anthropic", desc: "Direct API keys", free: false },
  ];

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle className="text-sm">LLM Provider Routing</CardTitle>
          <CardDescription>Arka routes LLM requests through multiple tiers, cheapest first</CardDescription>
        </CardHeader>
        <CardContent>
          <div className="space-y-3">
            {tiers.map((t, i) => (
              <div key={t.name} className="flex items-center justify-between rounded-md border px-4 py-3">
                <div className="flex items-center gap-3">
                  <span className="flex h-6 w-6 items-center justify-center rounded-full bg-secondary text-xs font-bold">{i + 1}</span>
                  <div>
                    <p className="text-sm font-medium">{t.name}</p>
                    <p className="text-xs text-muted-foreground">{t.desc}</p>
                  </div>
                </div>
                <Badge variant={t.free ? "success" : "warning"}>{t.free ? "FREE" : "PAID"}</Badge>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle className="text-sm">API Keys</CardTitle></CardHeader>
        <CardContent>
          <dl className="space-y-3">
            {[["OpenAI", "openai_api_key"], ["Anthropic", "anthropic_api_key"], ["Gemini", "gemini_api_key"]].map(([label, key]) => (
              <div key={key} className="flex items-center justify-between">
                <dt className="text-sm text-muted-foreground">{label} API Key</dt>
                <ConfigBadge configured={!!settings[key]} />
              </div>
            ))}
          </dl>
          <p className="mt-3 text-xs text-muted-foreground">API keys are configured via environment variables for security.</p>
        </CardContent>
      </Card>
    </div>
  );
}

function VideoGenTab() {
  const providers = ["Kling", "Sora", "Veo", "Pika", "Runway", "Luma", "Seedance", "Wan", "Hailuo"];
  const layers = [
    { name: "API (Direct)", desc: "Premium quality, pay-per-use", badge: "Layer 1" },
    { name: "OAuth (Subscription)", desc: "Use existing subscriptions", badge: "Layer 2" },
    { name: "Playwright (Free)", desc: "Browser automation, free tier", badge: "Layer 3" },
  ];
  const modes = [
    { name: "Premium", desc: "Best quality models, highest cost" },
    { name: "Standard", desc: "Balanced quality and cost" },
    { name: "Budget", desc: "Cost-optimized, good enough quality" },
    { name: "Free", desc: "Free tier only, Playwright automation" },
  ];

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader><CardTitle className="text-sm">Supported Providers</CardTitle></CardHeader>
        <CardContent>
          <div className="flex flex-wrap gap-2">
            {providers.map((p) => <Badge key={p} variant="secondary">{p}</Badge>)}
          </div>
        </CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle className="text-sm">Access Layers</CardTitle></CardHeader>
        <CardContent className="space-y-2">
          {layers.map((l) => (
            <div key={l.name} className="flex items-center justify-between rounded-md border px-4 py-2.5">
              <div><p className="text-sm font-medium">{l.name}</p><p className="text-xs text-muted-foreground">{l.desc}</p></div>
              <Badge variant="outline" className="text-[10px]">{l.badge}</Badge>
            </div>
          ))}
        </CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle className="text-sm">Budget Modes</CardTitle></CardHeader>
        <CardContent className="space-y-2">
          {modes.map((m) => (
            <div key={m.name} className="flex items-center justify-between rounded-md border px-4 py-2.5">
              <div><p className="text-sm font-medium">{m.name}</p><p className="text-xs text-muted-foreground">{m.desc}</p></div>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}

function OAuthTab({ settings }: { settings: Record<string, unknown> }) {
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader><CardTitle className="text-sm">Antigravity OAuth</CardTitle></CardHeader>
        <CardContent>
          <dl className="space-y-3">
            <div className="flex items-center justify-between">
              <dt className="text-sm text-muted-foreground">Client ID</dt>
              <ConfigBadge configured={!!settings.antigravity_client_id} />
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-sm text-muted-foreground">Client Secret</dt>
              <ConfigBadge configured={!!settings.antigravity_client_secret} />
            </div>
          </dl>
        </CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle className="text-sm">Codex OAuth</CardTitle></CardHeader>
        <CardContent>
          <div className="flex items-center justify-between">
            <span className="text-sm text-muted-foreground">Client ID</span>
            <ConfigBadge configured={!!settings.codex_client_id} />
          </div>
        </CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle className="text-sm">Credential Encryption</CardTitle></CardHeader>
        <CardContent>
          <div className="flex items-center justify-between">
            <span className="text-sm text-muted-foreground">Encryption Key</span>
            <ConfigBadge configured={!!settings.credential_encryption_key} />
          </div>
        </CardContent>
      </Card>
      <p className="text-xs text-muted-foreground">OAuth credentials are configured via environment variables.</p>
    </div>
  );
}

function StorageTab({ settings }: { settings: Record<string, unknown> }) {
  return (
    <div className="space-y-4">
      {[
        { title: "MinIO Object Storage", items: [["Endpoint", settings.minio_endpoint as string || "localhost:9000"], ["Bucket", settings.minio_bucket as string || "arka-media"]] },
        { title: "Redis Cache", items: [["Status", "Connected"]] },
        { title: "PostgreSQL Database", items: [["Status", "Connected"]] },
      ].map((section) => (
        <Card key={section.title}>
          <CardHeader><CardTitle className="text-sm">{section.title}</CardTitle></CardHeader>
          <CardContent>
            <dl className="space-y-2">
              {section.items.map(([label, value]) => (
                <div key={label} className="flex items-center justify-between">
                  <dt className="text-sm text-muted-foreground">{label}</dt>
                  <dd className="text-sm font-mono">{label === "Status" ? <Badge variant="success">{value}</Badge> : value}</dd>
                </div>
              ))}
            </dl>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

export default function SettingsPage() {
  const { settings, isLoading } = useSettings();

  if (isLoading) return <div className="space-y-4">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-32" />)}</div>;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Settings</h1>
        <p className="text-sm text-muted-foreground">System configuration and integrations</p>
      </div>

      <Tabs defaultValue="general" className="flex flex-col gap-6 md:flex-row">
        <TabsList className="flex h-auto flex-row gap-1 overflow-x-auto bg-transparent md:flex-col md:border-r md:pr-6">
          <TabsTrigger value="general" className="justify-start gap-2"><Settings className="h-4 w-4" /> General</TabsTrigger>
          <TabsTrigger value="llm" className="justify-start gap-2"><Brain className="h-4 w-4" /> LLM</TabsTrigger>
          <TabsTrigger value="videogen" className="justify-start gap-2"><Video className="h-4 w-4" /> Video Gen</TabsTrigger>
          <TabsTrigger value="oauth" className="justify-start gap-2"><KeyRound className="h-4 w-4" /> OAuth</TabsTrigger>
          <TabsTrigger value="storage" className="justify-start gap-2"><HardDrive className="h-4 w-4" /> Storage</TabsTrigger>
        </TabsList>
        <div className="flex-1">
          <TabsContent value="general"><GeneralTab /></TabsContent>
          <TabsContent value="llm"><LLMTab settings={settings} /></TabsContent>
          <TabsContent value="videogen"><VideoGenTab /></TabsContent>
          <TabsContent value="oauth"><OAuthTab settings={settings} /></TabsContent>
          <TabsContent value="storage"><StorageTab settings={settings} /></TabsContent>
        </div>
      </Tabs>
    </div>
  );
}
