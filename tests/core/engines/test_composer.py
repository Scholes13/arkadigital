"""Tests for VideoComposer (recipe-based segment stitching)."""

import os
import shutil
import pytest
from unittest.mock import AsyncMock, patch, MagicMock

from core.engines.composer import (
    VideoComposer,
    CompositionRecipe,
    Segment,
    SegmentType,
)
from core.engines.editor import EditResult


# ---------------------------------------------------------------------------
# Segment dataclass
# ---------------------------------------------------------------------------

class TestSegment:
    def test_defaults(self):
        s = Segment(index=0, duration=5.0)
        assert s.segment_type == SegmentType.CLIP
        assert s.file_path is None
        assert s.prompt == ""

    def test_ai_segment(self):
        s = Segment(
            index=0, duration=5.0,
            segment_type=SegmentType.AI_GENERATED,
            prompt="epic sunset",
            model="kling_3.0",
        )
        assert s.segment_type == SegmentType.AI_GENERATED
        assert s.prompt == "epic sunset"


class TestSegmentType:
    def test_values(self):
        assert SegmentType.AI_GENERATED == "ai_generated"
        assert SegmentType.CLIP == "clip"
        assert SegmentType.INTRO == "intro"
        assert SegmentType.OUTRO == "outro"


# ---------------------------------------------------------------------------
# CompositionRecipe
# ---------------------------------------------------------------------------

class TestCompositionRecipe:
    def test_total_duration(self):
        recipe = CompositionRecipe(
            target_duration=10,
            segments=[
                Segment(index=0, duration=5.0),
                Segment(index=1, duration=5.0),
            ],
        )
        assert recipe.total_duration == 10.0

    def test_segment_count(self):
        recipe = CompositionRecipe(
            target_duration=15,
            segments=[Segment(index=i, duration=5.0) for i in range(3)],
        )
        assert recipe.segment_count == 3

    def test_is_complete_false(self):
        recipe = CompositionRecipe(
            target_duration=5,
            segments=[Segment(index=0, duration=5.0)],
        )
        assert recipe.is_complete is False

    def test_is_complete_true(self):
        recipe = CompositionRecipe(
            target_duration=5,
            segments=[Segment(index=0, duration=5.0, file_path="/tmp/v.mp4")],
        )
        assert recipe.is_complete is True

    def test_defaults(self):
        recipe = CompositionRecipe(target_duration=10, segments=[])
        assert recipe.transition_type == "crossfade"
        assert recipe.transition_duration == 0.5
        assert recipe.output_fps == 30


# ---------------------------------------------------------------------------
# build_recipe
# ---------------------------------------------------------------------------

class TestBuildRecipe:
    def setup_method(self):
        self.composer = VideoComposer()

    def test_10s_in_5s_segments(self):
        recipe = self.composer.build_recipe(target_duration=10, segment_duration=5)
        assert len(recipe.segments) == 2
        assert recipe.total_duration == pytest.approx(10.0)

    def test_30s_in_5s_segments(self):
        recipe = self.composer.build_recipe(target_duration=30, segment_duration=5)
        assert len(recipe.segments) == 6
        assert recipe.total_duration == pytest.approx(30.0)

    def test_60s_in_10s_segments(self):
        recipe = self.composer.build_recipe(target_duration=60, segment_duration=10)
        assert len(recipe.segments) == 6
        assert recipe.total_duration == pytest.approx(60.0)

    def test_segments_indexed(self):
        recipe = self.composer.build_recipe(target_duration=15, segment_duration=5)
        indices = [s.index for s in recipe.segments]
        assert indices == [0, 1, 2]

    def test_invalid_target_raises(self):
        with pytest.raises(ValueError, match="positive"):
            self.composer.build_recipe(target_duration=0)

    def test_invalid_segment_duration_raises(self):
        with pytest.raises(ValueError, match="positive"):
            self.composer.build_recipe(target_duration=10, segment_duration=0)

    def test_custom_transition(self):
        recipe = self.composer.build_recipe(
            target_duration=10,
            transition_type="fade",
            transition_duration=1.0,
        )
        assert recipe.transition_type == "fade"
        assert recipe.transition_duration == 1.0

    def test_single_segment_if_target_less_than_segment(self):
        recipe = self.composer.build_recipe(target_duration=3, segment_duration=5)
        assert len(recipe.segments) == 1
        assert recipe.total_duration == pytest.approx(3.0)


# ---------------------------------------------------------------------------
# build_mixed_recipe
# ---------------------------------------------------------------------------

class TestBuildMixedRecipe:
    def setup_method(self):
        self.composer = VideoComposer()

    def test_alternate_pattern(self):
        recipe = self.composer.build_mixed_recipe(
            target_duration=20, ai_count=2, clip_count=2,
            pattern="alternate",
        )
        types = [s.segment_type for s in recipe.segments]
        assert types == [
            SegmentType.AI_GENERATED, SegmentType.CLIP,
            SegmentType.AI_GENERATED, SegmentType.CLIP,
        ]

    def test_ai_first_pattern(self):
        recipe = self.composer.build_mixed_recipe(
            target_duration=20, ai_count=2, clip_count=2,
            pattern="ai_first",
        )
        types = [s.segment_type for s in recipe.segments]
        assert types[:2] == [SegmentType.AI_GENERATED, SegmentType.AI_GENERATED]
        assert types[2:] == [SegmentType.CLIP, SegmentType.CLIP]

    def test_clips_first_pattern(self):
        recipe = self.composer.build_mixed_recipe(
            target_duration=20, ai_count=2, clip_count=2,
            pattern="clips_first",
        )
        types = [s.segment_type for s in recipe.segments]
        assert types[:2] == [SegmentType.CLIP, SegmentType.CLIP]

    def test_re_indexed(self):
        recipe = self.composer.build_mixed_recipe(
            target_duration=15, ai_count=1, clip_count=2,
        )
        indices = [s.index for s in recipe.segments]
        assert indices == [0, 1, 2]


# ---------------------------------------------------------------------------
# add_intro_outro
# ---------------------------------------------------------------------------

class TestAddIntroOutro:
    def setup_method(self):
        self.composer = VideoComposer()

    def test_add_intro(self):
        recipe = self.composer.build_recipe(target_duration=10)
        updated = self.composer.add_intro_outro(
            recipe, intro_path="/tmp/intro.mp4", intro_duration=3
        )
        assert updated.segments[0].segment_type == SegmentType.INTRO
        assert updated.segments[0].file_path == "/tmp/intro.mp4"
        assert updated.target_duration == 13.0

    def test_add_outro(self):
        recipe = self.composer.build_recipe(target_duration=10)
        updated = self.composer.add_intro_outro(
            recipe, outro_path="/tmp/outro.mp4", outro_duration=2
        )
        assert updated.segments[-1].segment_type == SegmentType.OUTRO
        assert updated.target_duration == 12.0

    def test_add_both(self):
        recipe = self.composer.build_recipe(target_duration=10)
        updated = self.composer.add_intro_outro(
            recipe,
            intro_path="/tmp/intro.mp4", intro_duration=3,
            outro_path="/tmp/outro.mp4", outro_duration=2,
        )
        assert updated.segments[0].segment_type == SegmentType.INTRO
        assert updated.segments[-1].segment_type == SegmentType.OUTRO
        assert updated.target_duration == 15.0

    def test_re_indexes(self):
        recipe = self.composer.build_recipe(target_duration=10)
        updated = self.composer.add_intro_outro(
            recipe, intro_path="/tmp/intro.mp4"
        )
        indices = [s.index for s in updated.segments]
        assert indices == list(range(len(updated.segments)))


# ---------------------------------------------------------------------------
# compose
# ---------------------------------------------------------------------------

class TestCompose:
    @pytest.mark.asyncio
    async def test_compose_incomplete_raises(self, tmp_path):
        composer = VideoComposer(output_dir=str(tmp_path))
        recipe = CompositionRecipe(
            target_duration=10,
            segments=[Segment(index=0, duration=5.0)],  # no file_path
        )
        with pytest.raises(ValueError, match="not complete"):
            await composer.compose(recipe)

    @pytest.mark.asyncio
    async def test_compose_single_segment(self, tmp_path):
        composer = VideoComposer(output_dir=str(tmp_path))
        seg_path = str(tmp_path / "seg0.mp4")
        with open(seg_path, "wb") as f:
            f.write(b"\x00" * 500)

        recipe = CompositionRecipe(
            target_duration=5,
            segments=[Segment(index=0, duration=5.0, file_path=seg_path)],
        )
        result = await composer.compose(recipe)
        assert os.path.exists(result.output_path)
        assert result.duration == 5.0
        assert "copy" in result.filters_applied

    @pytest.mark.asyncio
    async def test_compose_with_transitions(self, tmp_path):
        composer = VideoComposer(output_dir=str(tmp_path))
        segments = []
        for i in range(3):
            p = str(tmp_path / f"seg{i}.mp4")
            with open(p, "wb") as f:
                f.write(b"\x00" * 100)
            segments.append(Segment(index=i, duration=5.0, file_path=p))

        recipe = CompositionRecipe(
            target_duration=15, segments=segments,
        )

        mock_result = EditResult(
            output_path=str(tmp_path / "out.mp4"),
            duration=15, filesize_bytes=300, filters_applied=["xfade"],
        )
        with patch.object(
            composer._editor, "add_transition",
            new_callable=AsyncMock, return_value=mock_result,
        ):
            result = await composer.compose(recipe, with_transitions=True)
        assert result.duration == 15.0

    @pytest.mark.asyncio
    async def test_compose_without_transitions(self, tmp_path):
        composer = VideoComposer(output_dir=str(tmp_path))
        segments = []
        for i in range(2):
            p = str(tmp_path / f"seg{i}.mp4")
            with open(p, "wb") as f:
                f.write(b"\x00" * 100)
            segments.append(Segment(index=i, duration=5.0, file_path=p))

        recipe = CompositionRecipe(target_duration=10, segments=segments)

        mock_result = EditResult(
            output_path=str(tmp_path / "out.mp4"),
            duration=10, filesize_bytes=200, filters_applied=["concat"],
        )
        with patch.object(
            composer._editor, "concat",
            new_callable=AsyncMock, return_value=mock_result,
        ):
            result = await composer.compose(recipe, with_transitions=False)
        assert result.duration == 10.0


# ---------------------------------------------------------------------------
# interleave utility
# ---------------------------------------------------------------------------

class TestInterleave:
    def test_equal_length(self):
        result = VideoComposer._interleave([1, 2], ["a", "b"])
        assert result == [1, "a", 2, "b"]

    def test_unequal_length(self):
        result = VideoComposer._interleave([1, 2, 3], ["a"])
        assert result == [1, "a", 2, 3]

    def test_empty(self):
        result = VideoComposer._interleave([], [])
        assert result == []

    def test_one_empty(self):
        result = VideoComposer._interleave([1, 2], [])
        assert result == [1, 2]


# ---------------------------------------------------------------------------
# get_recipe_summary
# ---------------------------------------------------------------------------

class TestGetRecipeSummary:
    def test_summary_format(self):
        composer = VideoComposer()
        recipe = composer.build_recipe(target_duration=10, segment_duration=5)
        summary = composer.get_recipe_summary(recipe)
        assert "Composition Recipe" in summary
        assert "10" in summary
        assert "Segments: 2" in summary
        assert "Complete: False" in summary

    def test_summary_with_complete_recipe(self):
        composer = VideoComposer()
        recipe = CompositionRecipe(
            target_duration=5,
            segments=[
                Segment(index=0, duration=5.0, file_path="/tmp/v.mp4"),
            ],
        )
        summary = composer.get_recipe_summary(recipe)
        assert "Complete: True" in summary
        assert "✓" in summary
