"use client";

import { useMemo, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Skeleton } from "@/components/ui/skeleton";
import { Progress } from "@/components/ui/progress";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Eye, TrendingUp, BarChart3, Hash } from "lucide-react";
import { AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer, BarChart, Bar, Cell } from "recharts";
import { useMetrics, usePlaybooks, useTrending } from "@/hooks/use-analytics";
import { useNiches } from "@/hooks/use-niches";
import { formatNumber, formatRelativeTime } from "@/lib/utils";

const PLATFORM_COLORS: Record<string, string> = { tiktok: "#000000", youtube: "#FF0000", instagram: "#E4405F", facebook: "#1877F2" };
const PERIODS: Record<string, number> = { "7d": 7, "30d": 30, "90d": 90 };

export default function AnalyticsPage() {
  const [period, setPeriod] = useState("30d");
  const { metrics, isLoading: metricsLoading } = useMetrics();
  const { playbooks, isLoading: playbooksLoading } = usePlaybooks();
  const { trending, isLoading: trendingLoading } = useTrending();
  const { niches } = useNiches();

  const loading = metricsLoading || playbooksLoading || trendingLoading;

  const filteredMetrics = useMemo(() => {
    const cutoff = new Date();
    cutoff.setDate(cutoff.getDate() - PERIODS[period]);
    return metrics.filter((m) => new Date(m.tracked_date) >= cutoff);
  }, [metrics, period]);

  const totalViews = filteredMetrics.reduce((s, m) => s + m.views, 0);
  const totalEngagement = filteredMetrics.reduce((s, m) => s + m.likes + m.comments + m.shares, 0);
  const engagementRate = totalViews > 0 ? ((totalEngagement / totalViews) * 100).toFixed(2) : "0.00";

  const chartData = useMemo(() => {
    const byDate: Record<string, number> = {};
    filteredMetrics.forEach((m) => { byDate[m.tracked_date] = (byDate[m.tracked_date] ?? 0) + m.views; });
    return Object.entries(byDate).sort().map(([date, views]) => ({ date, views }));
  }, [filteredMetrics]);

  const platformData = useMemo(() => {
    const byPlatform: Record<string, number> = {};
    filteredMetrics.forEach((m) => { byPlatform[m.platform] = (byPlatform[m.platform] ?? 0) + m.views; });
    return Object.entries(byPlatform).map(([platform, views]) => ({ platform, views }));
  }, [filteredMetrics]);

  const sortedTrending = [...trending].sort((a, b) => b.velocity_score - a.velocity_score).slice(0, 15);
  const maxVelocity = sortedTrending[0]?.velocity_score || 1;

  const getNicheName = (id: number | null) => niches.find((n) => n.id === id)?.name ?? "—";

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold">Analytics</h1>
          <p className="text-sm text-muted-foreground">Performance metrics and insights</p>
        </div>
        <Tabs value={period} onValueChange={setPeriod}>
          <TabsList>
            <TabsTrigger value="7d">7d</TabsTrigger>
            <TabsTrigger value="30d">30d</TabsTrigger>
            <TabsTrigger value="90d">90d</TabsTrigger>
          </TabsList>
        </Tabs>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        {loading ? Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-24" />) : (
          <>
            <Card><CardContent className="p-4"><div className="flex items-center gap-3"><Eye className="h-8 w-8 text-blue-400" /><div><p className="text-xs text-muted-foreground">Total Views</p><p className="text-xl font-bold font-mono">{formatNumber(totalViews)}</p></div></div></CardContent></Card>
            <Card><CardContent className="p-4"><div className="flex items-center gap-3"><TrendingUp className="h-8 w-8 text-green-400" /><div><p className="text-xs text-muted-foreground">Engagement Rate</p><p className="text-xl font-bold font-mono">{engagementRate}%</p></div></div></CardContent></Card>
            <Card><CardContent className="p-4"><div className="flex items-center gap-3"><BarChart3 className="h-8 w-8 text-purple-400" /><div><p className="text-xs text-muted-foreground">Posts Tracked</p><p className="text-xl font-bold font-mono">{filteredMetrics.length}</p></div></div></CardContent></Card>
            <Card><CardContent className="p-4"><div className="flex items-center gap-3"><Hash className="h-8 w-8 text-rose-400" /><div><p className="text-xs text-muted-foreground">Trending Tags</p><p className="text-xl font-bold font-mono">{trending.length}</p></div></div></CardContent></Card>
          </>
        )}
      </div>

      {/* Charts */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader className="pb-2"><CardTitle className="text-sm font-medium">Views Over Time</CardTitle></CardHeader>
          <CardContent>
            {loading ? <Skeleton className="h-[250px]" /> : chartData.length === 0 ? (
              <p className="flex h-[250px] items-center justify-center text-sm text-muted-foreground">No data for this period</p>
            ) : (
              <ResponsiveContainer width="100%" height={250}>
                <AreaChart data={chartData}>
                  <defs><linearGradient id="viewsGrad" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#3b82f6" stopOpacity={0.3} /><stop offset="100%" stopColor="#3b82f6" stopOpacity={0} /></linearGradient></defs>
                  <XAxis dataKey="date" tick={{ fontSize: 10, fill: "#71717a" }} tickLine={false} axisLine={false} />
                  <YAxis tick={{ fontSize: 10, fill: "#71717a" }} tickLine={false} axisLine={false} tickFormatter={(v) => formatNumber(v)} />
                  <Tooltip contentStyle={{ background: "hsl(240 10% 3.9%)", border: "1px solid hsl(240 3.7% 15.9%)", borderRadius: "8px", color: "#fafafa", fontSize: 12 }} />
                  <Area type="monotone" dataKey="views" stroke="#3b82f6" fill="url(#viewsGrad)" strokeWidth={2} />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2"><CardTitle className="text-sm font-medium">Views by Platform</CardTitle></CardHeader>
          <CardContent>
            {loading ? <Skeleton className="h-[250px]" /> : platformData.length === 0 ? (
              <p className="flex h-[250px] items-center justify-center text-sm text-muted-foreground">No platform data</p>
            ) : (
              <ResponsiveContainer width="100%" height={250}>
                <BarChart data={platformData} layout="vertical">
                  <XAxis type="number" tick={{ fontSize: 10, fill: "#71717a" }} tickLine={false} axisLine={false} tickFormatter={(v) => formatNumber(v)} />
                  <YAxis type="category" dataKey="platform" tick={{ fontSize: 12, fill: "#fafafa" }} tickLine={false} axisLine={false} width={80} />
                  <Tooltip contentStyle={{ background: "hsl(240 10% 3.9%)", border: "1px solid hsl(240 3.7% 15.9%)", borderRadius: "8px", color: "#fafafa", fontSize: 12 }} />
                  <Bar dataKey="views" radius={[0, 4, 4, 0]}>
                    {platformData.map((entry) => <Cell key={entry.platform} fill={PLATFORM_COLORS[entry.platform] ?? "#6B7280"} />)}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Playbooks */}
      <Card>
        <CardHeader><CardTitle className="text-sm font-medium">Niche Playbooks</CardTitle></CardHeader>
        <CardContent>
          {playbooksLoading ? <Skeleton className="h-32" /> : playbooks.length === 0 ? (
            <p className="py-8 text-center text-sm text-muted-foreground">No playbook data yet. Playbooks are generated from post performance data.</p>
          ) : (
            <Accordion type="multiple">
              {playbooks.map((pb) => (
                <AccordionItem key={pb.id} value={pb.id.toString()}>
                  <AccordionTrigger className="text-sm">
                    <span className="flex items-center gap-2">
                      {getNicheName(pb.niche_id)} <Badge variant="outline" className="text-[10px] capitalize">{pb.platform}</Badge>
                    </span>
                  </AccordionTrigger>
                  <AccordionContent>
                    <div className="grid gap-4 md:grid-cols-2">
                      <div>
                        <p className="mb-1.5 text-xs font-medium text-muted-foreground">Top Hashtags</p>
                        <div className="flex flex-wrap gap-1">{(pb.top_hashtags ?? []).map((h) => <Badge key={h} variant="secondary" className="text-xs">#{h}</Badge>)}</div>
                      </div>
                      <div>
                        <p className="mb-1.5 text-xs font-medium text-muted-foreground">Best Posting Times</p>
                        <div className="flex flex-wrap gap-1">{(pb.best_times ?? []).map((t) => <Badge key={t} variant="outline" className="text-xs font-mono">{t}</Badge>)}</div>
                      </div>
                    </div>
                  </AccordionContent>
                </AccordionItem>
              ))}
            </Accordion>
          )}
        </CardContent>
      </Card>

      {/* Trending */}
      <Card>
        <CardHeader><CardTitle className="text-sm font-medium">Trending Hashtags</CardTitle></CardHeader>
        <CardContent className="p-0">
          {trendingLoading ? <Skeleton className="m-4 h-40" /> : sortedTrending.length === 0 ? (
            <p className="px-6 py-8 text-center text-sm text-muted-foreground">No trending data</p>
          ) : (
            <Table>
              <TableHeader><TableRow><TableHead>Hashtag</TableHead><TableHead>Platform</TableHead><TableHead>Velocity</TableHead><TableHead>Detected</TableHead></TableRow></TableHeader>
              <TableBody>
                {sortedTrending.map((t) => (
                  <TableRow key={t.id}>
                    <TableCell className="font-medium">#{t.hashtag}</TableCell>
                    <TableCell><Badge variant="outline" className="text-[10px] capitalize">{t.platform}</Badge></TableCell>
                    <TableCell>
                      <div className="flex items-center gap-2">
                        <Progress value={(t.velocity_score / maxVelocity) * 100} className="h-1.5 w-16" />
                        <span className="text-xs font-mono">{t.velocity_score.toFixed(1)}</span>
                      </div>
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground">{t.detected_at ? formatRelativeTime(t.detected_at) : "—"}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
