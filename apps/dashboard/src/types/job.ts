export type JobType = "clip" | "generate" | "publish" | "analyze";
export type JobStatus = "pending" | "processing" | "completed" | "failed";

export interface Job {
  id: number;
  type: JobType;
  status: JobStatus;
  niche_id: number | null;
  account_id: number | null;
  source_url: string | null;
  output_path: string | null;
  metadata: Record<string, unknown> | null;
  error_message: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface JobCreate {
  type: JobType;
  niche_id?: number | null;
  account_id?: number | null;
  source_url?: string | null;
  output_path?: string | null;
  metadata?: Record<string, unknown>;
}
