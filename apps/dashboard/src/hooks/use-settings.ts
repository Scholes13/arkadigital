import useSWR from "swr";
import { fetcher } from "@/lib/fetcher";
import { api } from "@/lib/api";
import type { AppSettings, CronJob, DashboardStats } from "@/types";

export function useSettings() {
  const { data, error, isLoading, mutate } = useSWR<AppSettings>("/settings", fetcher);
  return { settings: data ?? {}, error, isLoading, mutate };
}

export function useDashboardStats() {
  const { data, error, isLoading } = useSWR<DashboardStats>("/dashboard/stats", fetcher);
  return { stats: data, error, isLoading };
}

export function useCronJobs() {
  const { data, error, isLoading } = useSWR<CronJob[]>("/settings/cron-jobs", fetcher);
  return { cronJobs: data ?? [], error, isLoading };
}

export async function updateSettings(data: Partial<AppSettings>) {
  const res = await api.put("/settings", data);
  return res.data;
}
