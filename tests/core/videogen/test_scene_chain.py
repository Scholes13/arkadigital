"""Tests for SceneChainPipeline — character-consistent multi-segment generation."""

import os
import pytest
from unittest.mock import AsyncMock, MagicMock, patch, PropertyMock

from core.videogen.scene_chain import (
    SceneChainPipeline,
    SceneChainResult,
    ChainedSegmentResult,
)
from core.videogen.adapters.base import (
    BudgetMode,
    GenerationMode,
    GenerationRequest,
    GenerationResult,
)
from core.pipeline.contracts import PromptSegment
from core.engines.composer import (
    CompositionRecipe,
    Segment,
    SegmentType,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _ok_result(job_id: str = "job-1", video_url: str = "https://cdn/v.mp4") -> GenerationResult:
    return GenerationResult(
        job_id=job_id,
        status="completed",
        video_url=video_url,
        cost=0.50,
        raw={"model": "kling_3.0"},
    )


def _failed_result(error: str = "quota exceeded") -> GenerationResult:
    return GenerationResult(
        job_id="", status="failed", error=error,
    )


def _mock_router(side_effect=None, return_value=None):
    """Create a mock router with an async generate method."""
    router = MagicMock()
    if side_effect:
        router.generate = AsyncMock(side_effect=side_effect)
    else:
        router.generate = AsyncMock(return_value=return_value or _ok_result())
    return router


# ---------------------------------------------------------------------------
# SceneChainResult / ChainedSegmentResult dataclass
# ---------------------------------------------------------------------------

class TestChainedSegmentResult:
    def test_fields(self):
        seg = Segment(index=0, duration=5.0)
        r = ChainedSegmentResult(
            index=0,
            generation_result=_ok_result(),
            segment=seg,
            reference_image_used=None,
            last_frame_path="/tmp/frame.png",
        )
        assert r.index == 0
        assert r.last_frame_path == "/tmp/frame.png"
        assert r.reference_image_used is None


class TestSceneChainResult:
    def test_success_when_complete(self):
        recipe = CompositionRecipe(
            target_duration=10,
            segments=[
                Segment(index=0, duration=5.0, file_path="/tmp/a.mp4"),
                Segment(index=1, duration=5.0, file_path="/tmp/b.mp4"),
            ],
        )
        r = SceneChainResult(recipe=recipe, segments=[], total_cost=1.0)
        assert r.success is True

    def test_failure_when_incomplete(self):
        recipe = CompositionRecipe(
            target_duration=10,
            segments=[
                Segment(index=0, duration=5.0, file_path="/tmp/a.mp4"),
                Segment(index=1, duration=5.0),  # no file_path
            ],
        )
        r = SceneChainResult(recipe=recipe, segments=[])
        assert r.success is False

    def test_failure_when_errors(self):
        recipe = CompositionRecipe(
            target_duration=5,
            segments=[Segment(index=0, duration=5.0, file_path="/tmp/a.mp4")],
        )
        r = SceneChainResult(recipe=recipe, segments=[], errors=["boom"])
        assert r.success is False


# ---------------------------------------------------------------------------
# plan_chain() — no side effects, just planning
# ---------------------------------------------------------------------------

class TestPlanChain:
    def test_single_segment_is_t2v(self):
        pipe = SceneChainPipeline()
        plan = pipe.plan_chain(["A cosmic sunset"])
        assert len(plan) == 1
        assert plan[0]["mode"] == "t2v"
        assert plan[0]["uses_reference_image"] is False

    def test_three_segments_first_t2v_rest_i2v(self):
        pipe = SceneChainPipeline()
        plan = pipe.plan_chain(["Scene 1", "Scene 2", "Scene 3"])
        assert plan[0]["mode"] == "t2v"
        assert plan[1]["mode"] == "i2v"
        assert plan[2]["mode"] == "i2v"

    def test_first_image_makes_all_i2v(self):
        pipe = SceneChainPipeline()
        plan = pipe.plan_chain(
            ["S1", "S2"], first_segment_image="/tmp/ref.png",
        )
        assert plan[0]["mode"] == "i2v"
        assert plan[0]["uses_reference_image"] is True
        assert plan[1]["mode"] == "i2v"

    def test_custom_duration(self):
        pipe = SceneChainPipeline()
        plan = pipe.plan_chain(["A", "B"], segment_duration=10)
        assert plan[0]["duration"] == 10
        assert plan[1]["duration"] == 10

    def test_note_describes_chaining(self):
        pipe = SceneChainPipeline()
        plan = pipe.plan_chain(["A", "B", "C"])
        assert "text-to-video" in plan[0]["note"].lower()
        assert "segment 0" in plan[1]["note"].lower()
        assert "segment 1" in plan[2]["note"].lower()


# ---------------------------------------------------------------------------
# generate_chained() — core pipeline
# ---------------------------------------------------------------------------

class TestGenerateChained:
    @pytest.mark.asyncio
    async def test_empty_prompts_raises(self):
        pipe = SceneChainPipeline()
        with pytest.raises(ValueError, match="At least one prompt"):
            await pipe.generate_chained([])

    @pytest.mark.asyncio
    async def test_no_router_raises(self):
        """Pipeline with no router should record error and return failed result."""
        pipe = SceneChainPipeline(router=None)
        result = await pipe.generate_chained(["prompt"])
        assert len(result.errors) == 1
        assert "No VideoGenRouter" in result.errors[0]
        assert result.success is False

    @pytest.mark.asyncio
    async def test_single_segment_t2v(self):
        """Single prompt → pure T2V, no chaining needed."""
        router = _mock_router(return_value=_ok_result("j1"))
        pipe = SceneChainPipeline(router=router)

        # Mock download
        async def _download(job_id):
            return "/tmp/seg0.mp4"

        # Mock frame extraction (should NOT be called for single segment)
        with patch.object(pipe._editor, "extract_frame", new_callable=AsyncMock) as mock_frame:
            result = await pipe.generate_chained(
                ["Epic sunset"], download_fn=_download,
            )

        assert len(result.segments) == 1
        assert result.recipe.segment_count == 1
        # T2V — no reference image
        call_args = router.generate.call_args
        req: GenerationRequest = call_args[0][0]
        assert req.mode == GenerationMode.T2V
        assert req.image_url is None
        # Last frame NOT extracted (no next segment)
        mock_frame.assert_not_called()

    @pytest.mark.asyncio
    async def test_three_segments_chaining(self):
        """3 prompts → seg 0 is T2V, seg 1 & 2 are I2V with last frames."""
        router = _mock_router()
        pipe = SceneChainPipeline(router=router)

        call_index = 0

        async def _download(job_id):
            nonlocal call_index
            path = f"/tmp/seg{call_index}.mp4"
            call_index += 1
            return path

        frame_calls = []

        async def _fake_extract_frame(video_path, output_path=None, **kwargs):
            frame_path = output_path or f"{video_path}_frame.png"
            frame_calls.append({"video": video_path, "output": frame_path})
            return frame_path

        with patch.object(pipe._editor, "extract_frame", side_effect=_fake_extract_frame):
            result = await pipe.generate_chained(
                ["Scene 1", "Scene 2", "Scene 3"],
                download_fn=_download,
            )

        assert result.recipe.segment_count == 3
        assert len(result.segments) == 3
        assert result.total_cost == 1.5  # 3 × 0.50

        # Verify generation modes
        calls = router.generate.call_args_list
        assert len(calls) == 3

        req0: GenerationRequest = calls[0][0][0]
        assert req0.mode == GenerationMode.T2V
        assert req0.image_url is None

        req1: GenerationRequest = calls[1][0][0]
        assert req1.mode == GenerationMode.I2V
        assert req1.image_url is not None  # last frame of seg 0

        req2: GenerationRequest = calls[2][0][0]
        assert req2.mode == GenerationMode.I2V
        assert req2.image_url is not None  # last frame of seg 1

        # Frame extraction called for seg 0 and seg 1 (not seg 2 — last segment)
        assert len(frame_calls) == 2
        assert "seg0" in frame_calls[0]["video"]
        assert "seg1" in frame_calls[1]["video"]

    @pytest.mark.asyncio
    async def test_first_segment_image_forces_all_i2v(self):
        """When first_segment_image is given, even segment 0 is I2V."""
        router = _mock_router()
        pipe = SceneChainPipeline(router=router)

        async def _download(job_id):
            return "/tmp/seg.mp4"

        with patch.object(pipe._editor, "extract_frame", new_callable=AsyncMock,
                          return_value="/tmp/frame.png"):
            result = await pipe.generate_chained(
                ["S1", "S2"],
                first_segment_image="/tmp/character_ref.png",
                download_fn=_download,
            )

        calls = router.generate.call_args_list
        req0: GenerationRequest = calls[0][0][0]
        assert req0.mode == GenerationMode.I2V
        assert req0.image_url == "/tmp/character_ref.png"

    @pytest.mark.asyncio
    async def test_generation_failure_continues_pipeline(self):
        """If segment 1 fails, segment 2 should fall back to T2V."""
        call_count = 0

        async def _gen_side_effect(request, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 2:  # segment 1 fails
                raise Exception("Provider timeout")
            return _ok_result(f"j{call_count}")

        router = _mock_router(side_effect=_gen_side_effect)
        pipe = SceneChainPipeline(router=router)

        async def _download(job_id):
            return f"/tmp/{job_id}.mp4"

        with patch.object(pipe._editor, "extract_frame", new_callable=AsyncMock,
                          return_value="/tmp/frame.png"):
            result = await pipe.generate_chained(
                ["S1", "S2", "S3"], download_fn=_download,
            )

        assert len(result.segments) == 3
        assert len(result.errors) == 1  # segment 1 failed
        assert "segment_1" in result.errors[0]

        # Segment 2 (index=2) should be T2V because seg 1 has no last frame
        req2: GenerationRequest = router.generate.call_args_list[2][0][0]
        assert req2.mode == GenerationMode.T2V
        assert req2.image_url is None

    @pytest.mark.asyncio
    async def test_failed_generation_result_does_not_attempt_download(self):
        router = _mock_router(return_value=_failed_result("playwright browser missing"))
        pipe = SceneChainPipeline(router=router)

        async def _bad_download(job_id):
            raise AssertionError("download_fn should not be called for failed generation")

        with patch.object(pipe._editor, "extract_frame", new_callable=AsyncMock):
            result = await pipe.generate_chained(
                ["S1"],
                download_fn=_bad_download,
            )

        assert len(result.errors) == 1
        assert "playwright browser missing" in result.errors[0]
        assert result.recipe.segments[0].file_path is None

    @pytest.mark.asyncio
    async def test_frame_extraction_failure_falls_back_to_t2v(self):
        """If frame extraction fails, next segment uses T2V instead of I2V."""
        router = _mock_router()
        pipe = SceneChainPipeline(router=router)

        async def _download(job_id):
            return "/tmp/video.mp4"

        async def _bad_extract(*args, **kwargs):
            raise RuntimeError("ffmpeg not found")

        with patch.object(pipe._editor, "extract_frame", side_effect=_bad_extract):
            result = await pipe.generate_chained(
                ["S1", "S2"], download_fn=_download,
            )

        # Seg 1 should fall back to T2V
        calls = router.generate.call_args_list
        req1: GenerationRequest = calls[1][0][0]
        assert req1.mode == GenerationMode.T2V
        assert req1.image_url is None

    @pytest.mark.asyncio
    async def test_download_failure_records_error(self):
        """If download fails, pipeline records error but continues."""
        router = _mock_router()
        pipe = SceneChainPipeline(router=router)

        async def _bad_download(job_id):
            raise RuntimeError("download failed")

        with patch.object(pipe._editor, "extract_frame", new_callable=AsyncMock):
            result = await pipe.generate_chained(
                ["S1"], download_fn=_bad_download,
            )

        assert len(result.errors) == 1
        assert "download" in result.errors[0]

    @pytest.mark.asyncio
    async def test_recipe_target_duration(self):
        """Recipe target_duration = segment_count × segment_duration."""
        router = _mock_router()
        pipe = SceneChainPipeline(router=router)

        async def _download(job_id):
            return "/tmp/v.mp4"

        with patch.object(pipe._editor, "extract_frame", new_callable=AsyncMock,
                          return_value="/tmp/f.png"):
            result = await pipe.generate_chained(
                ["A", "B", "C"], segment_duration=5, download_fn=_download,
            )

        assert result.recipe.target_duration == 15
        assert result.recipe.segment_count == 3

    @pytest.mark.asyncio
    async def test_passes_style_hint_to_all_segments(self):
        router = _mock_router()
        pipe = SceneChainPipeline(router=router)

        async def _download(job_id):
            return "/tmp/v.mp4"

        with patch.object(pipe._editor, "extract_frame", new_callable=AsyncMock,
                          return_value="/tmp/f.png"):
            await pipe.generate_chained(
                ["S1", "S2"], style_hint="cinematic", download_fn=_download,
            )

        for call in router.generate.call_args_list:
            req: GenerationRequest = call[0][0]
            assert req.style_hint == "cinematic"

    @pytest.mark.asyncio
    async def test_passes_budget_mode(self):
        router = _mock_router()
        pipe = SceneChainPipeline(router=router)

        async def _download(job_id):
            return "/tmp/v.mp4"

        with patch.object(pipe._editor, "extract_frame", new_callable=AsyncMock,
                          return_value="/tmp/f.png"):
            await pipe.generate_chained(
                ["S1"], budget_mode=BudgetMode.FREE, download_fn=_download,
            )

        call_kwargs = router.generate.call_args[1]
        assert call_kwargs["budget_mode"] == BudgetMode.FREE

    @pytest.mark.asyncio
    async def test_segment_objects_preserve_per_segment_durations(self):
        router = _mock_router()
        pipe = SceneChainPipeline(router=router)

        async def _download(job_id):
            return f"/tmp/{job_id}.mp4"

        with patch.object(pipe._editor, "extract_frame", new_callable=AsyncMock,
                          return_value="/tmp/f.png"):
            result = await pipe.generate_chained(
                [
                    PromptSegment(segment_index=1, duration_seconds=8, prompt="Restore vise covered in rust."),
                    PromptSegment(segment_index=2, duration_seconds=12, prompt="Final reveal of polished vise."),
                ],
                download_fn=_download,
            )

        req0: GenerationRequest = router.generate.call_args_list[0][0][0]
        req1: GenerationRequest = router.generate.call_args_list[1][0][0]
        assert req0.duration == 8
        assert req1.duration == 12
        assert result.recipe.segments[0].duration == 8
        assert result.recipe.segments[1].duration == 12

    @pytest.mark.asyncio
    async def test_stop_on_first_error_halts_later_segments(self):
        call_count = 0

        async def _gen_side_effect(request, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 2:
                raise RuntimeError("provider timeout")
            return _ok_result(f"j{call_count}")

        router = _mock_router(side_effect=_gen_side_effect)
        pipe = SceneChainPipeline(router=router)

        async def _download(job_id):
            return f"/tmp/{job_id}.mp4"

        with patch.object(pipe._editor, "extract_frame", new_callable=AsyncMock,
                          return_value="/tmp/f.png"):
            result = await pipe.generate_chained(
                ["S1", "S2", "S3"],
                download_fn=_download,
                stop_on_first_error=True,
            )

        assert len(router.generate.call_args_list) == 2
        assert len(result.errors) == 1
        assert result.recipe.segment_count == 2

    @pytest.mark.asyncio
    async def test_segment_stores_reference_image(self):
        """Segment.reference_image should be set for I2V segments."""
        router = _mock_router()
        pipe = SceneChainPipeline(router=router)

        async def _download(job_id):
            return "/tmp/v.mp4"

        with patch.object(pipe._editor, "extract_frame", new_callable=AsyncMock,
                          return_value="/tmp/frame0.png"):
            result = await pipe.generate_chained(
                ["S1", "S2"], download_fn=_download,
            )

        seg0 = result.recipe.segments[0]
        seg1 = result.recipe.segments[1]
        assert seg0.reference_image is None  # T2V — no ref
        assert seg1.reference_image is not None  # I2V — uses frame from seg 0

    @pytest.mark.asyncio
    async def test_all_segments_are_ai_generated_type(self):
        router = _mock_router()
        pipe = SceneChainPipeline(router=router)

        async def _download(job_id):
            return "/tmp/v.mp4"

        with patch.object(pipe._editor, "extract_frame", new_callable=AsyncMock,
                          return_value="/tmp/f.png"):
            result = await pipe.generate_chained(
                ["S1", "S2", "S3"], download_fn=_download,
            )

        for seg in result.recipe.segments:
            assert seg.segment_type == SegmentType.AI_GENERATED


# ---------------------------------------------------------------------------
# VideoEditor.extract_frame()
# ---------------------------------------------------------------------------

class TestExtractFrame:
    @pytest.mark.asyncio
    async def test_extract_at_timestamp(self):
        from core.engines.editor import VideoEditor

        editor = VideoEditor()
        cmd_captured = []

        async def _mock_ffmpeg(cmd):
            cmd_captured.append(cmd)

        with patch.object(editor, "_run_ffmpeg", side_effect=_mock_ffmpeg):
            result = await editor.extract_frame("/tmp/video.mp4", timestamp=2.5)

        assert result.endswith(".png")
        cmd = cmd_captured[0]
        assert "-ss" in cmd
        ss_idx = cmd.index("-ss")
        assert cmd[ss_idx + 1] == "2.5"
        assert "-frames:v" in cmd
        assert "1" in cmd

    @pytest.mark.asyncio
    async def test_extract_last_frame(self):
        from core.engines.editor import VideoEditor

        editor = VideoEditor()
        cmd_captured = []

        async def _mock_ffmpeg(cmd):
            cmd_captured.append(cmd)

        probe_result = {"duration": 5.0, "width": 1080, "height": 1920,
                        "fps": 30, "codec": "", "audio_codec": "", "bitrate": 0, "filesize": 0}

        with patch.object(editor, "_run_ffmpeg", side_effect=_mock_ffmpeg), \
             patch.object(editor, "probe", new_callable=AsyncMock, return_value=probe_result):
            result = await editor.extract_frame(
                "/tmp/video.mp4", last_frame=True,
            )

        assert result.endswith(".png")
        cmd = cmd_captured[0]
        ss_idx = cmd.index("-ss")
        # Should seek near end: 5.0 - 0.05 = 4.95
        assert float(cmd[ss_idx + 1]) == pytest.approx(4.95, abs=0.1)

    @pytest.mark.asyncio
    async def test_extract_default_timestamp_zero(self):
        from core.engines.editor import VideoEditor

        editor = VideoEditor()
        cmd_captured = []

        async def _mock_ffmpeg(cmd):
            cmd_captured.append(cmd)

        with patch.object(editor, "_run_ffmpeg", side_effect=_mock_ffmpeg):
            await editor.extract_frame("/tmp/v.mp4")

        cmd = cmd_captured[0]
        ss_idx = cmd.index("-ss")
        assert cmd[ss_idx + 1] == "0.0"

    @pytest.mark.asyncio
    async def test_extract_custom_output_path(self):
        from core.engines.editor import VideoEditor

        editor = VideoEditor()

        async def _mock_ffmpeg(cmd):
            pass

        with patch.object(editor, "_run_ffmpeg", side_effect=_mock_ffmpeg):
            result = await editor.extract_frame(
                "/tmp/v.mp4", output_path="/tmp/custom_frame.png",
            )

        assert result == "/tmp/custom_frame.png"


# ---------------------------------------------------------------------------
# Segment dataclass updates (reference_image, last_frame_path)
# ---------------------------------------------------------------------------

class TestSegmentChainFields:
    def test_reference_image_default_none(self):
        s = Segment(index=0, duration=5.0)
        assert s.reference_image is None

    def test_last_frame_path_default_none(self):
        s = Segment(index=0, duration=5.0)
        assert s.last_frame_path is None

    def test_set_reference_image(self):
        s = Segment(
            index=1, duration=5.0,
            segment_type=SegmentType.AI_GENERATED,
            reference_image="/tmp/ref.png",
        )
        assert s.reference_image == "/tmp/ref.png"

    def test_set_last_frame(self):
        s = Segment(index=0, duration=5.0, last_frame_path="/tmp/frame.png")
        assert s.last_frame_path == "/tmp/frame.png"
