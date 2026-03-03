export interface PostMetric {
  id: number;
  post_id: string;
  platform: string;
  account_id: number;
  views: number;
  likes: number;
  comments: number;
  shares: number;
  caption: string | null;
  hashtags: string[];
  posted_at: string | null;
  tracked_date: string;
  created_at: string | null;
}

export interface NichePlaybook {
  id: number;
  niche_id: number;
  platform: string;
  top_hashtags: string[];
  best_times: string[];
  caption_patterns: string[];
  content_scores: Record<string, number>;
  updated_at: string | null;
}

export interface Trending {
  id: number;
  platform: string;
  niche_id: number | null;
  hashtag: string;
  velocity_score: number;
  detected_at: string | null;
}
