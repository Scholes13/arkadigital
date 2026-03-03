import useSWR from "swr";
import { fetcher } from "@/lib/fetcher";
import { api } from "@/lib/api";
import type { Niche, NicheCreate, NicheUpdate } from "@/types";

export function useNiches() {
  const { data, error, isLoading, mutate } = useSWR<Niche[]>("/niches", fetcher);
  return { niches: data ?? [], error, isLoading, mutate };
}

export function useNiche(id: number | null) {
  const { data, error, isLoading, mutate } = useSWR<Niche>(
    id ? `/niches/${id}` : null, fetcher
  );
  return { niche: data, error, isLoading, mutate };
}

export async function createNiche(data: NicheCreate) {
  const res = await api.post("/niches", data);
  return res.data;
}

export async function updateNiche(id: number, data: NicheUpdate) {
  const res = await api.patch(`/niches/${id}`, data);
  return res.data;
}

export async function deleteNiche(id: number) {
  await api.delete(`/niches/${id}`);
}
