export type VideoGenProvider = "flow";
export type AccessLayer = "playwright";
export type AccountType = "playwright_free" | "playwright_paid";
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
