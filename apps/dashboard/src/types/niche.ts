export interface Niche {
  id: number;
  name: string;
  watchlist_channels: string[];
  keywords: string[];
  posting_schedule: Record<string, unknown>;
  settings: Record<string, unknown>;
  created_at: string | null;
  updated_at: string | null;
}

export interface NicheCreate {
  name: string;
  watchlist_channels?: string[];
  keywords?: string[];
  posting_schedule?: Record<string, unknown>;
  settings?: Record<string, unknown>;
}

export interface NicheUpdate {
  name?: string;
  watchlist_channels?: string[];
  keywords?: string[];
  posting_schedule?: Record<string, unknown>;
  settings?: Record<string, unknown>;
}
