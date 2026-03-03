export type Platform = "tiktok" | "youtube" | "instagram" | "facebook";

export interface Account {
  id: number;
  platform: Platform;
  username: string;
  niche_id: number | null;
  status: string;
  created_at: string | null;
  updated_at: string | null;
}

export interface AccountCreate {
  platform: Platform;
  username: string;
  credentials: string;
  niche_id?: number | null;
  status?: string;
}

export interface AccountUpdate {
  platform?: Platform;
  username?: string;
  credentials?: string;
  niche_id?: number | null;
  status?: string;
}
