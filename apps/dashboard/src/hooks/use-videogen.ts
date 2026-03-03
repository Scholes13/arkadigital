import useSWR from "swr";
import { fetcher } from "@/lib/fetcher";
import { api } from "@/lib/api";
import type { VideoGenAccount, VideoGenAccountCreate, VideoGenAccountUpdate } from "@/types";

export function useVideoGenAccounts() {
  const { data, error, isLoading, mutate } = useSWR<VideoGenAccount[]>("/videogen/accounts", fetcher);
  return { accounts: data ?? [], error, isLoading, mutate };
}

export function useVideoGenAccount(id: number | null) {
  const { data, error, isLoading, mutate } = useSWR<VideoGenAccount>(
    id ? `/videogen/accounts/${id}` : null, fetcher
  );
  return { account: data, error, isLoading, mutate };
}

export async function createVideoGenAccount(data: VideoGenAccountCreate) {
  const res = await api.post("/videogen/accounts", data);
  return res.data;
}

export async function updateVideoGenAccount(id: number, data: VideoGenAccountUpdate) {
  const res = await api.patch(`/videogen/accounts/${id}`, data);
  return res.data;
}

export async function deleteVideoGenAccount(id: number) {
  await api.delete(`/videogen/accounts/${id}`);
}

export async function fetchVideoGenCredits(id: number) {
  const res = await api.get(`/videogen/accounts/${id}/credits`);
  return res.data;
}
