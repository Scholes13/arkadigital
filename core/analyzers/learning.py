"""Niche Playbook Builder — self-learning from post metrics.

Provides:
  - update_playbook(niche_id) → recompute from recent metrics
  - get_playbook_context(niche_id) → formatted string for LLM
  - get_best_hashtags(niche_id, n) → top performing hashtags
  - get_best_posting_times(niche_id) → best hours
  - get_content_type_scores(niche_id) → clip vs ai_generated performance
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class NichePlaybook:
    """Compiled playbook for a niche."""

    niche_id: str
    top_hashtags: list[str] = field(default_factory=list)
    best_posting_hours: list[int] = field(default_factory=list)
    content_type_scores: dict[str, float] = field(default_factory=dict)
    avg_engagement_rate: float = 0.0
    total_posts_analyzed: int = 0
    recommendations: list[str] = field(default_factory=list)

    def to_context(self) -> str:
        """Format as a context string for the LLM."""
        parts = [f"## Niche Playbook: {self.niche_id}"]

        if self.top_hashtags:
            tags = " ".join(f"#{h}" for h in self.top_hashtags[:10])
            parts.append(f"### Best Hashtags\n{tags}")

        if self.best_posting_hours:
            hours = ", ".join(f"{h}:00" for h in self.best_posting_hours)
            parts.append(f"### Best Posting Times (UTC)\n{hours}")

        if self.content_type_scores:
            scores = "\n".join(
                f"- {ct}: {score:.0f} avg views"
                for ct, score in sorted(
                    self.content_type_scores.items(), key=lambda x: x[1], reverse=True
                )
            )
            parts.append(f"### Content Type Performance\n{scores}")

        if self.avg_engagement_rate > 0:
            parts.append(
                f"### Engagement Rate\n{self.avg_engagement_rate:.2%}"
            )

        if self.recommendations:
            recs = "\n".join(f"- {r}" for r in self.recommendations)
            parts.append(f"### Recommendations\n{recs}")

        return "\n\n".join(parts)


class PlaybookBuilder:
    """Builds and maintains per-niche playbooks from post performance data.

    Usage::

        builder = PlaybookBuilder()
        builder.add_post_data("gaming", "clip", {"views": 5000, ...}, hashtags=["gaming"])
        playbook = builder.update_playbook("gaming")
        context = builder.get_playbook_context("gaming")
    """

    def __init__(self) -> None:
        self._post_data: dict[str, list[dict[str, Any]]] = {}  # niche_id → list of post records
        self._playbooks: dict[str, NichePlaybook] = {}

    def add_post_data(
        self,
        niche_id: str,
        content_type: str,
        metrics: dict[str, int],
        hashtags: list[str] | None = None,
        posting_hour: int | None = None,
    ) -> None:
        """Add a post's performance data for learning."""
        self._post_data.setdefault(niche_id, []).append({
            "content_type": content_type,
            "metrics": metrics,
            "hashtags": hashtags or [],
            "posting_hour": posting_hour,
        })

    def update_playbook(self, niche_id: str) -> NichePlaybook:
        """Recompute the playbook from all post data for a niche."""
        posts = self._posts_for_niche(niche_id)

        if not posts:
            playbook = NichePlaybook(niche_id=niche_id)
            self._playbooks[niche_id] = playbook
            return playbook

        playbook = NichePlaybook(
            niche_id=niche_id,
            total_posts_analyzed=len(posts),
        )

        # Best hashtags: rank by avg views of posts containing them
        hashtag_views: dict[str, list[int]] = {}
        for post in posts:
            views = post["metrics"].get("views", 0)
            for tag in post["hashtags"]:
                hashtag_views.setdefault(tag, []).append(views)

        if hashtag_views:
            sorted_tags = sorted(
                hashtag_views.keys(),
                key=lambda t: sum(hashtag_views[t]) / len(hashtag_views[t]),
                reverse=True,
            )
            playbook.top_hashtags = sorted_tags[:10]

        # Best posting hours
        hour_views: dict[int, list[int]] = {}
        for post in posts:
            hour = post.get("posting_hour")
            if hour is not None:
                hour_views.setdefault(hour, []).append(
                    post["metrics"].get("views", 0)
                )

        if hour_views:
            sorted_hours = sorted(
                hour_views.keys(),
                key=lambda h: sum(hour_views[h]) / len(hour_views[h]),
                reverse=True,
            )
            playbook.best_posting_hours = sorted_hours[:3]

        # Content type scores
        type_views: dict[str, list[int]] = {}
        for post in posts:
            ct = post["content_type"]
            type_views.setdefault(ct, []).append(
                post["metrics"].get("views", 0)
            )
        playbook.content_type_scores = {
            ct: sum(views) / len(views) for ct, views in type_views.items()
        }

        # Avg engagement rate
        total_views = sum(p["metrics"].get("views", 0) for p in posts)
        total_engagements = sum(
            p["metrics"].get("likes", 0) +
            p["metrics"].get("comments", 0) +
            p["metrics"].get("shares", 0)
            for p in posts
        )
        playbook.avg_engagement_rate = total_engagements / max(total_views, 1)

        # Recommendations
        if playbook.content_type_scores:
            best_type = max(playbook.content_type_scores, key=playbook.content_type_scores.get)
            playbook.recommendations.append(
                f"Focus on '{best_type}' content — highest avg views"
            )
        if playbook.best_posting_hours:
            playbook.recommendations.append(
                f"Post around {playbook.best_posting_hours[0]}:00 UTC for best reach"
            )

        self._playbooks[niche_id] = playbook
        return playbook

    @staticmethod
    def parent_niche_id(niche_id: str) -> str | None:
        """Return the parent niche id for hierarchical niche keys."""
        if ":" not in niche_id:
            return None
        return niche_id.split(":", 1)[0]

    def child_niche_ids(self, parent_niche_id: str) -> list[str]:
        """Return known child niche ids for a parent niche."""
        children = {
            niche_id
            for niche_id in self._post_data
            if niche_id.startswith(f"{parent_niche_id}:")
        }
        return sorted(children)

    def _posts_for_niche(self, niche_id: str) -> list[dict[str, Any]]:
        """Return direct or rolled-up post records for a niche."""
        if ":" in niche_id:
            return list(self._post_data.get(niche_id, []))

        posts: list[dict[str, Any]] = []
        for key, values in self._post_data.items():
            if key == niche_id or key.startswith(f"{niche_id}:"):
                posts.extend(values)
        return posts

    def get_playbook(self, niche_id: str) -> NichePlaybook | None:
        """Get the current playbook for a niche."""
        return self._playbooks.get(niche_id)

    def get_playbook_context(self, niche_id: str) -> str:
        """Get the formatted LLM context for a niche playbook."""
        playbook = self._playbooks.get(niche_id)
        if not playbook:
            return ""
        return playbook.to_context()

    def get_best_hashtags(self, niche_id: str, n: int = 10) -> list[str]:
        """Get top performing hashtags for a niche."""
        playbook = self._playbooks.get(niche_id)
        if not playbook:
            return []
        return playbook.top_hashtags[:n]

    def get_best_posting_times(self, niche_id: str) -> list[int]:
        """Get best posting hours (UTC) for a niche."""
        playbook = self._playbooks.get(niche_id)
        if not playbook:
            return []
        return playbook.best_posting_hours

    def get_content_type_scores(self, niche_id: str) -> dict[str, float]:
        """Get content type performance scores for a niche."""
        playbook = self._playbooks.get(niche_id)
        if not playbook:
            return {}
        return playbook.content_type_scores

    def clear_data(self, niche_id: str) -> None:
        """Clear all post data and playbook for a niche."""
        self._post_data.pop(niche_id, None)
        self._playbooks.pop(niche_id, None)
