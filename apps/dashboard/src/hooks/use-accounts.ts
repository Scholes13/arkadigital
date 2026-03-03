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
