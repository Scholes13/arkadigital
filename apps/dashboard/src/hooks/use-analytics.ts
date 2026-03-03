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
