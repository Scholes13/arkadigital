from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest


class _FakeFlowClient:
    """Mock Flow API client that simulates video generation."""

    def __init__(self, output_dir: Path) -> None:
        self._output_dir = output_dir
        self._project_id = "test_project_123"
        self._call_count = 0

    async def create_project(self, title: str) -> str:
        return self._project_id

    async def generate_text_to_video(self, prompt: str, project_id: str, **kwargs) -> dict:
        self._call_count += 1
        return {
            "operations": [
                {
                    "operation": {
                        "name": f"media_{self._call_count}",
                    }
                }
            ]
        }

    async def generate_image_to_video(
        self, prompt: str, project_id: str, start_image_path: str, **kwargs
    ) -> dict:
        self._call_count += 1
        return {
            "operations": [
                {
                    "operation": {
                        "name": f"media_{self._call_count}",
                    }
                }
            ]
        }

    async def wait_for_completion(self, media_name: str, project_id: str) -> None:
        pass

    async def download_video(self, media_name: str, output_dir: str) -> str:
        video_path = self._output_dir / f"{media_name}.mp4"
        self._create_fake_video(video_path)
        return str(video_path)

    def _create_fake_video(self, path: Path) -> None:
        """Create a minimal valid MP4 file for testing."""
        import cv2

        path.parent.mkdir(parents=True, exist_ok=True)
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(path), fourcc, 10.0, (640, 480))
        
        # Write 50 frames (5 seconds at 10fps)
        import numpy as np
        for i in range(50):
            frame = np.zeros((480, 640, 3), dtype=np.uint8)
            frame[:, :] = (i * 5, 100, 200)
            writer.write(frame)
        writer.release()

    async def close(self) -> None:
        pass


@pytest.mark.asyncio
async def test_flow_short_runner_generates_real_video_artifacts(tmp_path: Path) -> None:
    """Test that FlowShortRunner produces real .mp4 files, not .txt placeholders."""
    from core.agent.flow_short_runner import FlowShortRunner

    client = _FakeFlowClient(tmp_path)
    runner = FlowShortRunner(
        client_factory=lambda: client,
        output_dir=tmp_path,
    )

    result = await runner.run(
        title="Test Video",
        prompts=["Prompt 1", "Prompt 2", "Prompt 3"],
    )

    # Verify segments are real video files
    assert len(result.segments) == 3
    for segment in result.segments:
        assert segment.output_path.endswith(".mp4"), f"Expected .mp4, got {segment.output_path}"
        assert Path(segment.output_path).exists()
        assert Path(segment.output_path).stat().st_size > 0

    # Verify final video exists and is not empty
    assert result.final_video_path.endswith(".mp4")
    final_path = Path(result.final_video_path)
    assert final_path.exists()
    assert final_path.stat().st_size > 0


@pytest.mark.asyncio
async def test_flow_short_runner_chains_t2v_then_i2v(tmp_path: Path) -> None:
    """Test that first segment uses t2v, subsequent segments use i2v."""
    from core.agent.flow_short_runner import FlowShortRunner

    client = _FakeFlowClient(tmp_path)
    runner = FlowShortRunner(
        client_factory=lambda: client,
        output_dir=tmp_path,
    )

    result = await runner.run(
        title="Chained Video",
        prompts=["First prompt", "Second prompt"],
    )

    assert len(result.segments) == 2
    assert result.segments[0].mode == "t2v"
    assert result.segments[1].mode == "i2v"


@pytest.mark.asyncio
async def test_flow_short_runner_extracts_last_frames(tmp_path: Path) -> None:
    """Test that last frames are extracted for i2v chaining."""
    from core.agent.flow_short_runner import FlowShortRunner

    client = _FakeFlowClient(tmp_path)
    runner = FlowShortRunner(
        client_factory=lambda: client,
        output_dir=tmp_path,
    )

    result = await runner.run(
        title="Frame Test",
        prompts=["Prompt 1", "Prompt 2"],
    )

    # First segment should have a last frame
    assert result.segments[0].last_frame_path is not None
    assert Path(result.segments[0].last_frame_path).exists()
    assert result.segments[0].last_frame_path.endswith(".png")


@pytest.mark.asyncio
async def test_flow_short_runner_composes_final_video(tmp_path: Path) -> None:
    """Test that segments are composed into a final video."""
    from core.agent.flow_short_runner import FlowShortRunner

    client = _FakeFlowClient(tmp_path)
    runner = FlowShortRunner(
        client_factory=lambda: client,
        output_dir=tmp_path,
    )

    result = await runner.run(
        title="Composed Video",
        prompts=["Prompt 1", "Prompt 2", "Prompt 3"],
    )

    # Final video should exist
    final_path = Path(result.final_video_path)
    assert final_path.exists()
    assert final_path.name.endswith("_final.mp4")


@pytest.mark.asyncio
async def test_flow_short_runner_preserves_prompt_api(tmp_path: Path) -> None:
    """Test that the prompt-based API still works (backward compatibility)."""
    from core.agent.flow_short_runner import FlowShortRunner

    client = _FakeFlowClient(tmp_path)
    runner = FlowShortRunner(
        client_factory=lambda: client,
        output_dir=tmp_path,
    )

    # This is how educational_shorts_agent calls it
    result = await runner.run(
        title="Educational Short",
        prompts=["Hook", "Explanation", "Payoff"],
    )

    assert result.project_id == "test_project_123"
    assert len(result.segments) == 3
    assert result.final_video_path != ""


@pytest.mark.asyncio
async def test_flow_short_runner_handles_single_segment(tmp_path: Path) -> None:
    """Test that single-segment videos work correctly."""
    from core.agent.flow_short_runner import FlowShortRunner

    client = _FakeFlowClient(tmp_path)
    runner = FlowShortRunner(
        client_factory=lambda: client,
        output_dir=tmp_path,
    )

    result = await runner.run(title="Single", prompts=["Only prompt"])

    assert len(result.segments) == 1
    assert result.final_video_path == result.segments[0].video_path


@pytest.mark.asyncio
async def test_flow_short_runner_rejects_empty_segments(tmp_path: Path) -> None:
    from core.agent.flow_short_runner import FlowShortRunner

    client = _FakeFlowClient(tmp_path)
    runner = FlowShortRunner(
        client_factory=lambda: client,
        output_dir=tmp_path,
    )

    with pytest.raises(ValueError, match="segments must not be empty"):
        await runner.run(title="Empty Segments", segments=[])


def test_flow_short_runner_preserves_audio_filters_during_speed_adjustment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from core.agent.flow_short_runner import FlowShortRunner

    commands: list[list[str]] = []

    def fake_run(command: list[str], check: bool, capture_output: bool):
        commands.append(command)
        return MagicMock()

    runner = FlowShortRunner(output_dir=tmp_path)
    monkeypatch.setattr(runner, "_resolve_ffmpeg_executable", lambda: "ffmpeg")
    monkeypatch.setattr("core.agent.flow_short_runner.run", fake_run)

    adjusted_path = runner._adjust_segment_timing(
        "input.mp4",
        speed_factor=4.0,
        target_duration=5.0,
        prefer_speed_adjustment=True,
    )

    assert adjusted_path.endswith("_adjusted.mp4")
    assert len(commands) == 1
    assert "-an" not in commands[0]
    assert "-filter:a" in commands[0]
    audio_filter = commands[0][commands[0].index("-filter:a") + 1]
    assert audio_filter == "atempo=2,atempo=2"
