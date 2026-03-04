"use client";

import { Users, CalendarClock, Video, Eye, Wallet, TrendingUp } from "lucide-react";
import { StatCard } from "@/components/dashboard/stat-card";
import { JobFeed } from "@/components/dashboard/job-feed";
import { CreditChart } from "@/components/dashboard/credit-chart";
import { TrendingList } from "@/components/dashboard/trending-list";
import { useAccounts } from "@/hooks/use-accounts";
import { useJobs } from "@/hooks/use-jobs";
import { useVideoGenAccounts } from "@/hooks/use-videogen";
import { useTrending } from "@/hooks/use-analytics";
import { formatNumber, formatCurrency } from "@/lib/utils";

export default function DashboardPage() {
  const { accounts, isLoading: loadingAccounts } = useAccounts();
  const { jobs, isLoading: loadingJobs } = useJobs();
  const { accounts: vgAccounts, isLoading: loadingVG } = useVideoGenAccounts();
  const { trending, isLoading: loadingTrending } = useTrending();

  const activeJobs = jobs.filter((j) => j.status === "pending" || j.status === "processing").length;
  const videoCount = jobs.filter((j) => j.type === "generate" && j.status === "completed").length;
  const creditBalance = vgAccounts.reduce((s, a) => s + a.credit_balance, 0);

  const loading = loadingAccounts || loadingJobs || loadingVG || loadingTrending;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Dashboard</h1>
        <p className="text-sm text-muted-foreground">Overview of your content automation</p>
      </div>

      <div className="grid grid-cols-2 gap-4 md:grid-cols-3 lg:grid-cols-6">
        <StatCard icon={Users} label="Accounts" value={formatNumber(accounts.length)} iconColor="text-blue-400" loading={loading} />
        <StatCard icon={CalendarClock} label="Active Jobs" value={activeJobs} iconColor="text-amber-400" loading={loading} />
        <StatCard icon={Video} label="Videos" value={formatNumber(videoCount)} iconColor="text-purple-400" loading={loading} />
        <StatCard icon={Eye} label="Views" value={formatNumber(0)} iconColor="text-green-400" loading={loading} />
        <StatCard icon={Wallet} label="Credits" value={formatCurrency(creditBalance)} iconColor="text-emerald-400" loading={loading} />
        <StatCard icon={TrendingUp} label="Trending" value={trending.length} iconColor="text-rose-400" loading={loading} />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <CreditChart />
        <JobFeed />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <TrendingList />
      </div>
    </div>
  );
}
