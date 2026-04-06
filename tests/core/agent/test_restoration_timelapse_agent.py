"""Tests for restoration timelapse agent."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from core.agent.restoration_timelapse_agent import (
    PromptValidationError,
    RestorationTimelapseAgent,
)
from core.agent.restoration_timelapse_library import RestorationVocabulary
from core.agent.restoration_timelapse_schema import (
    RestorationAgentRunResult,
    RestorationCreativePackage,
)
from core.agent.flow_short_runner import ShortRunResult, ShortSegmentResult


@pytest.fixture
def mock_brain():
    """Mock brain for testing."""
    brain = MagicMock()
    brain.complete = AsyncMock()
    return brain


@pytest.fixture
def mock_short_runner():
    """Mock short runner for testing."""
    runner = MagicMock()
    runner.run = AsyncMock(
        return_value=ShortRunResult(
            title="Test Restoration",
            project_id="test_project_123",
            segments=[
                ShortSegmentResult(
                    index=0,
                    mode="t2v",
                    prompt="Test prompt 1",
                    video_path="/tmp/seg0.mp4",
                    last_frame_path="/tmp/seg0_last.png",
                    target_duration_seconds=5.0,
                    applied_speed=3.0,
                    actual_duration_seconds=5.1,
                ),
                ShortSegmentResult(
                    index=1,
                    mode="i2v",
                    prompt="Test prompt 2",
                    video_path="/tmp/seg1.mp4",
                    last_frame_path="/tmp/seg1_last.png",
                    target_duration_seconds=5.0,
                    applied_speed=4.0,
                    actual_duration_seconds=4.9,
                ),
            ],
            final_video_path="/tmp/final.mp4",
        )
    )
    return runner


@pytest.fixture
def mock_publisher():
    """Mock publisher for testing."""
    publisher = MagicMock()
    publisher.publish = AsyncMock()
    return publisher


@pytest.fixture
def mock_tracker():
    """Mock tracker for testing."""
    tracker = MagicMock()
    tracker.track_post = MagicMock()
    return tracker


class TestRestorationVocabulary:
    """Tests for RestorationVocabulary."""

    def test_normalize_subniche_canonical(self):
        """Test normalization of canonical subniche keys."""
        assert (
            RestorationVocabulary.normalize_subniche("restorasi:renovasi-rumah")
            == "restorasi:renovasi-rumah"
        )
        assert (
            RestorationVocabulary.normalize_subniche("restorasi:restorasi-mobil")
            == "restorasi:restorasi-mobil"
        )
        assert (
            RestorationVocabulary.normalize_subniche("restorasi:restorasi-objek-kecil")
            == "restorasi:restorasi-objek-kecil"
        )

    def test_normalize_subniche_aliases(self):
        """Test normalization of subniche aliases."""
        assert (
            RestorationVocabulary.normalize_subniche("renovasi-rumah")
            == "restorasi:renovasi-rumah"
        )
        assert (
            RestorationVocabulary.normalize_subniche("restorasi-mobil")
            == "restorasi:restorasi-mobil"
        )
        assert (
            RestorationVocabulary.normalize_subniche("car-restoration")
            == "restorasi:restorasi-mobil"
        )

    def test_get_subjects(self):
        """Test getting subjects for a subniche."""
        subjects = RestorationVocabulary.get_subjects("restorasi:renovasi-rumah")
        assert len(subjects) > 0
        assert "dapur tua" in subjects

    def test_get_materials(self):
        """Test getting materials for a subniche."""
        materials = RestorationVocabulary.get_materials("restorasi:restorasi-mobil")
        assert len(materials) > 0
        assert "bodi logam" in materials

    def test_get_damage_profiles(self):
        """Test getting damage profiles for a subniche."""
        damage_profiles = RestorationVocabulary.get_damage_profiles("restorasi:restorasi-objek-kecil")
        assert len(damage_profiles) > 0
        assert "kulit retak dan kering" in damage_profiles

    def test_get_actions(self):
        """Test getting actions for a phase."""
        actions = RestorationVocabulary.get_actions("deep_cleaning")
        assert len(actions) > 0
        assert "pembersihan menyeluruh" in actions

    def test_get_audio_cues(self):
        """Test getting audio cues for a phase."""
        audio_cues = RestorationVocabulary.get_audio_cues("repair_or_rebuild")
        assert len(audio_cues) > 0
        assert "power tool sounds" in audio_cues


class TestRestorationTimelapseAgent:
    """Tests for RestorationTimelapseAgent."""

    @pytest.mark.asyncio
    async def test_fallback_package_generation(self, tmp_path, mock_short_runner):
        """Test fallback package generation without brain."""
        agent = RestorationTimelapseAgent(
            brain=None,
            short_runner=mock_short_runner,
            output_dir=tmp_path / "outputs",
        )

        result = await agent.run(
            subniche="restorasi:renovasi-rumah",
            concept="dapur vintage",
            dry_run_publish=True,
        )

        assert isinstance(result, RestorationAgentRunResult)
        assert result.creative_package.subniche == "restorasi:renovasi-rumah"
        assert "dapur vintage" in result.creative_package.concept.lower()
        assert len(result.creative_package.beat_sheet.phases) >= 3
        assert result.production.project_id == "test_project_123"

    @pytest.mark.asyncio
    async def test_15_second_3_phase_path(self, tmp_path, mock_short_runner):
        """Test 15-second / 3-phase path for objek-kecil."""
        agent = RestorationTimelapseAgent(
            brain=None,
            short_runner=mock_short_runner,
            output_dir=tmp_path / "outputs",
        )

        result = await agent.run(
            subniche="restorasi:restorasi-objek-kecil",
            dry_run_publish=True,
        )

        assert result.creative_package.beat_sheet.total_duration_seconds == 15.0
        assert len(result.creative_package.beat_sheet.phases) == 3

    @pytest.mark.asyncio
    async def test_20_second_4_phase_path(self, tmp_path, mock_short_runner):
        """Test 20-second / 4-phase path for renovasi-rumah."""
        agent = RestorationTimelapseAgent(
            brain=None,
            short_runner=mock_short_runner,
            output_dir=tmp_path / "outputs",
        )

        result = await agent.run(
            subniche="restorasi:renovasi-rumah",
            dry_run_publish=True,
        )

        assert result.creative_package.beat_sheet.total_duration_seconds == 20.0
        assert len(result.creative_package.beat_sheet.phases) == 4

    @pytest.mark.asyncio
    async def test_30_second_5_phase_path(self, tmp_path, mock_short_runner):
        """Test 30-second / 5-phase path for restorasi-mobil."""
        agent = RestorationTimelapseAgent(
            brain=None,
            short_runner=mock_short_runner,
            output_dir=tmp_path / "outputs",
        )

        result = await agent.run(
            subniche="restorasi:restorasi-mobil",
            dry_run_publish=True,
        )

        assert result.creative_package.beat_sheet.total_duration_seconds == 30.0
        assert len(result.creative_package.beat_sheet.phases) == 5

    @pytest.mark.asyncio
    async def test_prompts_include_timelapse_and_audio_cues(self, tmp_path, mock_short_runner):
        """Test that generated prompts include timelapse and audio cues."""
        agent = RestorationTimelapseAgent(
            brain=None,
            short_runner=mock_short_runner,
            output_dir=tmp_path / "outputs",
        )

        result = await agent.run(
            subniche="restorasi:restorasi-mobil",
            dry_run_publish=True,
        )

        for phase in result.creative_package.beat_sheet.phases:
            prompt_lower = phase.prompt.lower()
            # Check for timelapse indicators
            assert any(
                keyword in prompt_lower
                for keyword in ["timelapse", "accelerated", "fast-motion", "speed"]
            )
            # Check for no narration
            assert "no narration" in prompt_lower
            # Check for audio cues
            assert "audio" in prompt_lower

    @pytest.mark.asyncio
    async def test_structured_fields_populated(self, tmp_path, mock_short_runner):
        """Test that structured fields are populated in fallback."""
        agent = RestorationTimelapseAgent(
            brain=None,
            short_runner=mock_short_runner,
            output_dir=tmp_path / "outputs",
        )

        result = await agent.run(
            subniche="restorasi:restorasi-objek-kecil",
            dry_run_publish=True,
        )

        pkg = result.creative_package
        assert pkg.damage_profile
        assert pkg.condition_start
        assert pkg.finish_state
        assert pkg.final_reveal_style
        
        bs = pkg.beat_sheet
        assert bs.damage_profile
        assert bs.condition_start
        assert bs.finish_state
        assert bs.final_reveal_style

    @pytest.mark.asyncio
    async def test_reveal_style_used_in_prompt(self, tmp_path, mock_short_runner):
        """Test that reveal style is used in final reveal prompt."""
        agent = RestorationTimelapseAgent(
            brain=None,
            short_runner=mock_short_runner,
            output_dir=tmp_path / "outputs",
        )

        result = await agent.run(
            subniche="restorasi:restorasi-mobil",
            dry_run_publish=True,
        )

        final_phase = result.creative_package.beat_sheet.phases[-1]
        assert final_phase.phase_name == "final_reveal"
        
        reveal_style = result.creative_package.final_reveal_style
        # Check that reveal style appears in the prompt
        assert reveal_style.lower() in final_phase.prompt.lower()

    @pytest.mark.asyncio
    async def test_prompt_validation_rejects_missing_no_narration(self, tmp_path, mock_short_runner):
        """Test prompt validation rejects prompts missing 'no narration'."""
        agent = RestorationTimelapseAgent(
            brain=None,
            short_runner=mock_short_runner,
            output_dir=tmp_path / "outputs",
        )

        with pytest.raises(PromptValidationError, match="no narration"):
            agent._validate_prompt("Timelapse of restoration. Native audio: workshop sounds.")

    @pytest.mark.asyncio
    async def test_prompt_validation_rejects_missing_timelapse_language(self, tmp_path, mock_short_runner):
        """Test prompt validation rejects prompts missing timelapse language."""
        agent = RestorationTimelapseAgent(
            brain=None,
            short_runner=mock_short_runner,
            output_dir=tmp_path / "outputs",
        )

        with pytest.raises(PromptValidationError, match="timelapse/process language"):
            agent._validate_prompt("Restoration of car. No narration. Native audio: sounds.")

    @pytest.mark.asyncio
    async def test_prompt_validation_rejects_missing_audio_intent(self, tmp_path, mock_short_runner):
        """Test prompt validation rejects prompts missing audio intent."""
        agent = RestorationTimelapseAgent(
            brain=None,
            short_runner=mock_short_runner,
            output_dir=tmp_path / "outputs",
        )

        with pytest.raises(PromptValidationError, match="audio intent"):
            agent._validate_prompt("Timelapse restoration process. No narration.")

    @pytest.mark.asyncio
    async def test_prompt_validation_accepts_valid_prompt(self, tmp_path, mock_short_runner):
        """Test prompt validation accepts valid prompts."""
        agent = RestorationTimelapseAgent(
            brain=None,
            short_runner=mock_short_runner,
            output_dir=tmp_path / "outputs",
        )

        # Should not raise
        agent._validate_prompt(
            "Timelapse restoration of vintage car. No narration. Native audio: workshop sounds."
        )

    @pytest.mark.asyncio
    async def test_timing_validation_excellent(self, tmp_path, mock_short_runner):
        """Test timing validation marks excellent timing."""
        agent = RestorationTimelapseAgent(
            brain=None,
            short_runner=mock_short_runner,
            output_dir=tmp_path / "outputs",
        )

        result = await agent.run(
            subniche="restorasi:restorasi-objek-kecil",
            dry_run_publish=True,
        )

        assert result.production.timing_status in ["excellent", "good", "acceptable"]
        assert "max_deviation_pct" in result.production.timing_notes
        assert "segment_timing" in result.production.timing_notes

    @pytest.mark.asyncio
    async def test_brain_assisted_generation(self, tmp_path, mock_brain, mock_short_runner):
        """Test brain-assisted creative package generation."""
        mock_brain.complete.return_value = MagicMock(
            content=json.dumps(
                {
                    "platform": "youtube_shorts",
                    "niche": "restorasi",
                    "subniche": "restorasi:restorasi-objek-kecil",
                    "concept": "Restorasi jam tangan antik",
                    "subject": "jam tangan antik",
                    "material": "logam",
                    "damage_profile": "logam berkarat",
                    "condition_start": "sangat rusak dan terabaikan",
                    "finish_state": "seperti baru kembali",
                    "final_reveal_style": "rotating turntable showcase",
                    "hook": "Transformasi jam tangan antik yang berkarat!",
                    "beat_sheet": {
                        "total_duration_seconds": 20.0,
                        "phases": [
                            {
                                "phase_name": "discovery",
                                "duration_seconds": 4.0,
                                "timelapse_speed": 1.0,
                                "prompt": "Timelapse inspection of antique watch. No narration. Native audio: inspection sounds.",
                                "visual_notes": "Close-up of rust",
                                "audio_cues": "ambient workshop",
                            },
                            {
                                "phase_name": "deep_cleaning",
                                "duration_seconds": 5.0,
                                "timelapse_speed": 3.0,
                                "prompt": "Accelerated cleaning timelapse. No narration. Native audio: scrubbing sounds.",
                                "visual_notes": "Cleaning process",
                                "audio_cues": "water and brush",
                            },
                            {
                                "phase_name": "repair_or_rebuild",
                                "duration_seconds": 6.0,
                                "timelapse_speed": 4.0,
                                "prompt": "Fast-motion repair timelapse. No narration. Native audio: tool sounds.",
                                "visual_notes": "Mechanical repair",
                                "audio_cues": "precision tools",
                            },
                            {
                                "phase_name": "final_reveal",
                                "duration_seconds": 5.0,
                                "timelapse_speed": 1.0,
                                "prompt": "Timelapse dramatic reveal of restored watch. No narration. Native audio: showcase atmosphere.",
                                "visual_notes": "Rotating showcase",
                                "audio_cues": "satisfying completion",
                            },
                        ],
                    },
                    "title": "Restorasi Jam Tangan Antik",
                    "description": "Proses restorasi jam tangan antik yang berkarat",
                    "hashtags": ["#restorasi", "#timelapse"],
                    "audio_status": "planned",
                    "risk_notes": {"confidence": 0.8},
                }
            )
        )

        agent = RestorationTimelapseAgent(
            brain=mock_brain,
            short_runner=mock_short_runner,
            output_dir=tmp_path / "outputs",
        )

        result = await agent.run(
            subniche="restorasi:restorasi-objek-kecil",
            dry_run_publish=True,
        )

        assert result.creative_package.concept == "Restorasi jam tangan antik"
        assert len(result.creative_package.beat_sheet.phases) == 4
        mock_brain.complete.assert_called_once()

    @pytest.mark.asyncio
    async def test_brain_fallback_on_error(self, tmp_path, mock_brain, mock_short_runner):
        """Test fallback when brain fails."""
        mock_brain.complete.side_effect = Exception("Brain error")

        agent = RestorationTimelapseAgent(
            brain=mock_brain,
            short_runner=mock_short_runner,
            output_dir=tmp_path / "outputs",
        )

        result = await agent.run(
            subniche="restorasi:renovasi-rumah",
            dry_run_publish=True,
        )

        assert isinstance(result, RestorationAgentRunResult)
        assert result.creative_package.subniche == "restorasi:renovasi-rumah"

    @pytest.mark.asyncio
    async def test_brain_fallback_on_empty_phases(self, tmp_path, mock_brain, mock_short_runner):
        """Test fallback when brain returns an unusable empty beat sheet."""
        mock_brain.complete.return_value = MagicMock(
            content=json.dumps(
                {
                    "platform": "youtube_shorts",
                    "niche": "restorasi",
                    "subniche": "restorasi:restorasi-mobil",
                    "concept": "Restorasi mobil kosong",
                    "beat_sheet": {
                        "total_duration_seconds": 20.0,
                        "phases": [],
                    },
                }
            )
        )

        agent = RestorationTimelapseAgent(
            brain=mock_brain,
            short_runner=mock_short_runner,
            output_dir=tmp_path / "outputs",
        )

        result = await agent.run(
            subniche="restorasi:restorasi-mobil",
            dry_run_publish=True,
        )

        assert len(result.creative_package.beat_sheet.phases) >= 3
        _, kwargs = mock_short_runner.run.await_args
        assert kwargs["segments"]

    @pytest.mark.asyncio
    async def test_artifacts_written(self, tmp_path, mock_short_runner):
        """Test that artifacts are written to disk."""
        agent = RestorationTimelapseAgent(
            brain=None,
            short_runner=mock_short_runner,
            output_dir=tmp_path / "outputs",
        )

        result = await agent.run(
            subniche="restorasi:restorasi-mobil",
            dry_run_publish=True,
        )

        artifacts_dir = Path(result.artifacts_dir)
        assert artifacts_dir.exists()
        assert (artifacts_dir / "creative_package.json").exists()
        assert (artifacts_dir / "beat_sheet.json").exists()
        assert (artifacts_dir / "production.json").exists()

    @pytest.mark.asyncio
    async def test_publish_and_track(self, tmp_path, mock_short_runner, mock_publisher, mock_tracker):
        """Test publishing and tracking."""
        from core.publishers.base import Platform, PublishResult, PublishStatus

        mock_publisher.publish.return_value = PublishResult(
            post_id="yt_12345",
            platform=Platform.YOUTUBE,
            status=PublishStatus.PUBLISHED,
            url="https://youtube.com/shorts/12345",
        )

        agent = RestorationTimelapseAgent(
            brain=None,
            short_runner=mock_short_runner,
            publisher=mock_publisher,
            tracker=mock_tracker,
            output_dir=tmp_path / "outputs",
        )

        result = await agent.run(
            subniche="restorasi:restorasi-objek-kecil",
            dry_run_publish=False,
        )

        assert result.publish_result is not None
        assert result.publish_result.post_id == "yt_12345"
        mock_publisher.publish.assert_called_once()
        mock_tracker.track_post.assert_called_once_with(
            "yt_12345",
            "youtube",
            niche_id="restorasi:restorasi-objek-kecil",
            content_type="ai_generated",
        )

    @pytest.mark.asyncio
    async def test_invalid_subniche_raises_error(self, tmp_path, mock_short_runner):
        """Test that invalid subniche raises ValueError."""
        agent = RestorationTimelapseAgent(
            brain=None,
            short_runner=mock_short_runner,
            output_dir=tmp_path / "outputs",
        )

        with pytest.raises(ValueError, match="Invalid subniche"):
            await agent.run(
                subniche="invalid:subniche",
                dry_run_publish=True,
            )

    @pytest.mark.asyncio
    async def test_concept_history_tracking(self, tmp_path, mock_short_runner):
        """Test that concept history is tracked."""
        agent = RestorationTimelapseAgent(
            brain=None,
            short_runner=mock_short_runner,
            output_dir=tmp_path / "outputs",
        )

        result = await agent.run(
            subniche="restorasi:renovasi-rumah",
            concept="kamar mandi vintage",
            dry_run_publish=True,
        )

        history_path = tmp_path / "outputs" / "concept_history.jsonl"
        assert history_path.exists()

        lines = history_path.read_text().strip().split("\n")
        assert len(lines) == 1

        record = json.loads(lines[0])
        assert record["fingerprint"] == result.fingerprint
        assert "kamar mandi vintage" in record["concept"].lower()
        assert record["subniche"] == "restorasi:renovasi-rumah"

    @pytest.mark.asyncio
    async def test_subniche_key_property(self, tmp_path, mock_short_runner):
        """Test subniche_key property returns correct value."""
        agent = RestorationTimelapseAgent(
            brain=None,
            short_runner=mock_short_runner,
            output_dir=tmp_path / "outputs",
        )

        result = await agent.run(
            subniche="restorasi:restorasi-mobil",
            dry_run_publish=True,
        )

        assert result.subniche_key == "restorasi:restorasi-mobil"

