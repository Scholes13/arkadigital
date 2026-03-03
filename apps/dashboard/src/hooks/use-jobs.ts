import useSWR from "swr";
import { fetcher } from "@/lib/fetcher";
import { api } from "@/lib/api";
import type { Job, JobCreate } from "@/types";

export function useJobs(params?: Record<string, string>) {
  const query = params ? "?" + new URLSearchParams(params).toString() : "";
  const { data, error, isLoading, mutate } = useSWR<Job[]>(`/jobs${query}`, fetcher);
  return { jobs: data ?? [], error, isLoading, mutate };
}

export function useJob(id: number | null) {
  const { data, error, isLoading, mutate } = useSWR<Job>(
    id ? `/jobs/${id}` : null, fetcher
  );
  return { job: data, error, isLoading, mutate };
}

export async function createJob(data: JobCreate) {
  const res = await api.post("/jobs", data);
  return res.data;
}

export async function deleteJob(id: number) {
  await api.delete(`/jobs/${id}`);
}
