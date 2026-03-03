export interface AppSettings {
  [key: string]: unknown;
}

export interface CronJob {
  name: string;
  schedule: string;
  task_type: string;
  description: string;
  status: string;
}

export interface DashboardStats {
  account_count: number;
  active_job_count: number;
  video_count: number;
  total_views: number;
  credit_balance: number;
  trending_count: number;
}
