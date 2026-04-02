"""Tests for PlaybookBuilder (Learning Engine)."""

import pytest

from core.analyzers.learning import NichePlaybook, PlaybookBuilder


class TestNichePlaybook:
    def test_defaults(self):
        pb = NichePlaybook(niche_id="gaming")
        assert pb.total_posts_analyzed == 0
        assert pb.top_hashtags == []

    def test_to_context_empty(self):
        pb = NichePlaybook(niche_id="gaming")
        ctx = pb.to_context()
        assert "gaming" in ctx

    def test_to_context_full(self):
        pb = NichePlaybook(
            niche_id="gaming",
            top_hashtags=["gaming", "fps", "esports"],
            best_posting_hours=[18, 20, 22],
            content_type_scores={"clip": 5000.0, "ai_generated": 3000.0},
            avg_engagement_rate=0.065,
            recommendations=["Focus on clips"],
        )
        ctx = pb.to_context()
        assert "#gaming" in ctx
        assert "18:00" in ctx
        assert "clip" in ctx
        assert "6.50%" in ctx
        assert "Focus on clips" in ctx


class TestPlaybookBuilder:
    def test_add_post_data(self):
        builder = PlaybookBuilder()
        builder.add_post_data(
            "gaming", "clip",
            {"views": 1000, "likes": 50},
            hashtags=["gaming", "fps"],
            posting_hour=18,
        )
        assert len(builder._post_data["gaming"]) == 1

    def test_update_playbook_empty(self):
        builder = PlaybookBuilder()
        pb = builder.update_playbook("gaming")
        assert pb.total_posts_analyzed == 0

    def test_update_playbook_with_data(self):
        builder = PlaybookBuilder()
        builder.add_post_data("gaming", "clip",
                              {"views": 5000, "likes": 200, "comments": 30, "shares": 10},
                              hashtags=["gaming", "fps"], posting_hour=18)
        builder.add_post_data("gaming", "clip",
                              {"views": 3000, "likes": 100, "comments": 10, "shares": 5},
                              hashtags=["gaming", "esports"], posting_hour=20)
        builder.add_post_data("gaming", "ai_generated",
                              {"views": 8000, "likes": 400, "comments": 50, "shares": 20},
                              hashtags=["gaming", "ai"], posting_hour=18)

        pb = builder.update_playbook("gaming")
        assert pb.total_posts_analyzed == 3
        assert "gaming" in pb.top_hashtags
        assert 18 in pb.best_posting_hours
        assert pb.content_type_scores["ai_generated"] > pb.content_type_scores["clip"]
        assert pb.avg_engagement_rate > 0

    def test_top_hashtags_ordered(self):
        builder = PlaybookBuilder()
        # "winner" appears in the high-view post
        builder.add_post_data("n", "clip", {"views": 10000}, hashtags=["winner"])
        builder.add_post_data("n", "clip", {"views": 100}, hashtags=["loser"])

        pb = builder.update_playbook("n")
        assert pb.top_hashtags[0] == "winner"

    def test_best_posting_times(self):
        builder = PlaybookBuilder()
        builder.add_post_data("n", "clip", {"views": 8000}, posting_hour=20)
        builder.add_post_data("n", "clip", {"views": 2000}, posting_hour=8)

        pb = builder.update_playbook("n")
        assert pb.best_posting_hours[0] == 20

    def test_content_type_scores(self):
        builder = PlaybookBuilder()
        builder.add_post_data("n", "clip", {"views": 3000})
        builder.add_post_data("n", "ai_generated", {"views": 7000})

        scores = builder.update_playbook("n").content_type_scores
        assert scores["ai_generated"] == 7000.0
        assert scores["clip"] == 3000.0

    def test_recommendations(self):
        builder = PlaybookBuilder()
        builder.add_post_data("n", "clip", {"views": 3000}, posting_hour=18)
        builder.add_post_data("n", "ai_generated", {"views": 7000}, posting_hour=20)

        pb = builder.update_playbook("n")
        assert len(pb.recommendations) >= 1
        assert any("ai_generated" in r for r in pb.recommendations)

    def test_get_playbook(self):
        builder = PlaybookBuilder()
        assert builder.get_playbook("gaming") is None
        builder.add_post_data("gaming", "clip", {"views": 100})
        builder.update_playbook("gaming")
        assert builder.get_playbook("gaming") is not None

    def test_get_playbook_context(self):
        builder = PlaybookBuilder()
        builder.add_post_data("gaming", "clip", {"views": 5000}, hashtags=["gaming"])
        builder.update_playbook("gaming")
        ctx = builder.get_playbook_context("gaming")
        assert "gaming" in ctx

    def test_get_playbook_context_no_playbook(self):
        builder = PlaybookBuilder()
        assert builder.get_playbook_context("nope") == ""

    def test_get_best_hashtags(self):
        builder = PlaybookBuilder()
        builder.add_post_data("n", "clip", {"views": 100}, hashtags=["tag1", "tag2"])
        builder.update_playbook("n")
        tags = builder.get_best_hashtags("n", n=5)
        assert len(tags) == 2

    def test_get_best_hashtags_no_playbook(self):
        builder = PlaybookBuilder()
        assert builder.get_best_hashtags("nope") == []

    def test_get_best_posting_times(self):
        builder = PlaybookBuilder()
        builder.add_post_data("n", "clip", {"views": 100}, posting_hour=18)
        builder.update_playbook("n")
        assert builder.get_best_posting_times("n") == [18]

    def test_get_content_type_scores(self):
        builder = PlaybookBuilder()
        builder.add_post_data("n", "clip", {"views": 100})
        builder.update_playbook("n")
        assert "clip" in builder.get_content_type_scores("n")

    def test_get_content_type_scores_no_playbook(self):
        builder = PlaybookBuilder()
        assert builder.get_content_type_scores("nope") == {}

    def test_clear_data(self):
        builder = PlaybookBuilder()
        builder.add_post_data("n", "clip", {"views": 100})
        builder.update_playbook("n")
        builder.clear_data("n")
        assert builder.get_playbook("n") is None
        assert "n" not in builder._post_data

    def test_parent_restorasi_rollup_aggregates_subniches(self):
        builder = PlaybookBuilder()
        builder.add_post_data(
            "restorasi:restorasi-mobil",
            "ai_generated",
            {"views": 9000, "likes": 900, "comments": 120, "shares": 80},
            hashtags=["restorasi", "mobil"],
            posting_hour=20,
        )
        builder.add_post_data(
            "restorasi:renovasi-rumah",
            "ai_generated",
            {"views": 3000, "likes": 210, "comments": 30, "shares": 20},
            hashtags=["restorasi", "rumah"],
            posting_hour=18,
        )

        playbook = builder.update_playbook("restorasi")

        assert playbook.niche_id == "restorasi"
        assert playbook.total_posts_analyzed == 2
        assert playbook.content_type_scores["ai_generated"] == 6000.0
        assert "restorasi" in playbook.top_hashtags

    def test_parent_restorasi_rollup_handles_partial_subniche_data(self):
        builder = PlaybookBuilder()
        builder.add_post_data(
            "restorasi:restorasi-objek-kecil",
            "ai_generated",
            {"views": 2400, "likes": 200, "comments": 20, "shares": 10},
            hashtags=["restorasi", "objek"],
            posting_hour=9,
        )

        playbook = builder.update_playbook("restorasi")

        assert playbook.total_posts_analyzed == 1
        assert playbook.best_posting_hours == [9]
        assert playbook.content_type_scores["ai_generated"] == 2400.0
