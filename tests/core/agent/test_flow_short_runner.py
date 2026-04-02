from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest


def _write_test_video(path: Path, color: tuple[int, int, int], num_frames: int = 8) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(
        str(path),
        cv2.VideoWriter_fourcc(*"mp4v"),
        10.0,
        (64, 64),
    )
    frame = np.full((64, 64, 3), color, dtype=np.uint8)
    for _ in range(num_frames):
        writer.write(frame)
    writer.release()


class _FakeFlowClient:
    def __init__(self, output_dir: Path) -> None:
        self.output_dir = output_dir
        self.calls: list[tuple[str, str, dict]] = []
        self.current_media: dict[str, Path] = {}

    async def create_project(self, title: str) -> str:
        return "proj_test"

    async def generate_text_to_video(self, prompt: str, project_id: str, duration_seconds: float | None = None, **kwargs) -> dict:
        call_kwargs = {**kwargs}
        if duration_seconds is not None:
            call_kwargs["duration_seconds"] = duration_seconds
        self.calls.append(("t2v", prompt, call_kwargs))
        media_name = f"media_{len(self.calls)}"
        path = self.output_dir / f"{media_name}.mp4"
        _write_test_video(path, (0, 0, 255))
        self.current_media[media_name] = path
        return {"operations": [{"operation": {"name": media_name}}]}

    async def generate_image_to_video(self, prompt: str, project_id: str, start_image_path: str, duration_seconds: float | None = None, **kwargs) -> dict:
        assert Path(start_image_path).exists()
        call_kwargs = {**kwargs}
        if duration_seconds is not None:
            call_kwargs["duration_seconds"] = duration_seconds
        self.calls.append(("i2v", prompt, call_kwargs))
        media_name = f"media_{len(self.calls)}"
        path = self.output_dir / f"{media_name}.mp4"
        _write_test_video(path, (0, 255, 0))
        self.current_media[media_name] = path
        return {"operations": [{"operation": {"name": media_name}}]}

    async def wait_for_completion(self, media_name: str, project_id: str) -> dict:
        return {"mediaMetadata": {"mediaStatus": {"mediaGenerationStatus": "MEDIA_GENERATION_STATUS_SUCCEEDED"}}}

    async def download_video(self, media_name: str, output_dir: str) -> str:
        return str(self.current_media[media_name])

    async def close(self) -> None:
        return None


@pytest.mark.asyncio
async def test_flow_short_runner_uses_t2v_then_i2v(tmp_path: Path) -> None:
    from core.agent.flow_short_runner import FlowShortRunner

    client = _FakeFlowClient(tmp_path)
    runner = FlowShortRunner(client_factory=lambda: client, output_dir=tmp_path)

    result = await runner.run(
        title="Banana Facts",
        prompts=["segment one", "segment two", "segment three"],
    )

    assert [segment.mode for segment in result.segments] == ["t2v", "i2v", "i2v"]
    assert Path(result.final_video_path).exists()
    assert len(client.calls) == 3
    assert result.segments[0].last_frame_path is not None
    assert Path(result.segments[0].last_frame_path).exists()


def test_flow_short_runner_prefers_ffmpeg_concat_for_final_video(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from core.agent.flow_short_runner import FlowShortRunner, ShortSegmentResult

    calls = {}

    def fake_run(cmd, check, capture_output):
        calls["cmd"] = cmd
        output_path = Path(cmd[-1])
        output_path.write_bytes(b"final")

        class _Result:
            returncode = 0

        return _Result()

    import core.agent.flow_short_runner as flow_short_runner

    monkeypatch.setattr(flow_short_runner, "shutil", SimpleNamespace(which=lambda name: "C:/ffmpeg.exe"), raising=False)
    monkeypatch.setattr(flow_short_runner, "run", fake_run, raising=False)

    runner = FlowShortRunner(output_dir=tmp_path)
    segments = [
        ShortSegmentResult(index=0, mode="t2v", prompt="a", video_path=str(tmp_path / "a.mp4")),
        ShortSegmentResult(index=1, mode="i2v", prompt="b", video_path=str(tmp_path / "b.mp4")),
    ]
    for segment in segments:
        Path(segment.video_path).write_bytes(b"video")

    final_path = runner._compose_final_video(segments, "Audio Test")

    assert Path(final_path).exists()
    assert calls["cmd"][0] == "C:/ffmpeg.exe"
    assert "-f" in calls["cmd"]
    assert "concat" in calls["cmd"]


@pytest.mark.asyncio
async def test_flow_short_runner_rejects_empty_prompts(tmp_path: Path) -> None:
    from core.agent.flow_short_runner import FlowShortRunner

    client = _FakeFlowClient(tmp_path)
    runner = FlowShortRunner(client_factory=lambda: client, output_dir=tmp_path)

    with pytest.raises(ValueError, match="prompts must not be empty"):
        await runner.run(title="Test", prompts=[])


@pytest.mark.asyncio
async def test_flow_short_runner_single_segment_passthrough(tmp_path: Path) -> None:
    from core.agent.flow_short_runner import FlowShortRunner

    client = _FakeFlowClient(tmp_path)
    runner = FlowShortRunner(client_factory=lambda: client, output_dir=tmp_path)

    result = await runner.run(title="Single Segment", prompts=["only one"])

    assert len(result.segments) == 1
    assert result.final_video_path == result.segments[0].video_path


@pytest.mark.asyncio
async def test_flow_short_runner_raises_on_malformed_api_response(tmp_path: Path) -> None:
    from core.agent.flow_short_runner import FlowShortRunner

    class _MalformedClient:
        async def create_project(self, title: str) -> str:
            return "proj_test"

        async def generate_text_to_video(self, prompt: str, project_id: str, duration_seconds: float | None = None, **kwargs) -> dict:
            return {"invalid": "response"}

        async def close(self) -> None:
            return None

    runner = FlowShortRunner(client_factory=lambda: _MalformedClient(), output_dir=tmp_path)

    with pytest.raises(RuntimeError, match="Malformed Flow API response"):
        await runner.run(title="Test", prompts=["prompt"])


@pytest.mark.asyncio
async def test_segment_specs_pass_duration_hints(tmp_path: Path) -> None:
    """Segment specs with duration_seconds pass hints to Flow client."""
    from core.agent.flow_short_runner import FlowShortRunner, ShortSegmentSpec

    client = _FakeFlowClient(tmp_path)
    runner = FlowShortRunner(client_factory=lambda: client, output_dir=tmp_path)

    result = await runner.run(
        title="Timed Segments",
        segments=[
            ShortSegmentSpec(prompt="first", duration_seconds=3.0),
            ShortSegmentSpec(prompt="second", duration_seconds=5.0),
        ],
    )

    assert len(result.segments) == 2
    assert client.calls[0][2].get("duration_seconds") == 3.0
    assert client.calls[1][2].get("duration_seconds") == 5.0


@pytest.mark.asyncio
async def test_segment_specs_reuse_last_frame(tmp_path: Path) -> None:
    """Segment specs maintain last-frame continuity."""
    from core.agent.flow_short_runner import FlowShortRunner, ShortSegmentSpec

    client = _FakeFlowClient(tmp_path)
    runner = FlowShortRunner(client_factory=lambda: client, output_dir=tmp_path)

    result = await runner.run(
        title="Continuity Test",
        segments=[
            ShortSegmentSpec(prompt="first"),
            ShortSegmentSpec(prompt="second"),
        ],
    )

    assert result.segments[0].mode == "t2v"
    assert result.segments[1].mode == "i2v"
    assert result.segments[0].last_frame_path is not None
    assert Path(result.segments[0].last_frame_path).exists()


@pytest.mark.asyncio
async def test_composition_trims_long_segments(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Composition can trim segments that exceed target duration."""
    from core.agent.flow_short_runner import FlowShortRunner, ShortSegmentSpec

    client = _FakeFlowClient(tmp_path)
    
    # Create a longer video (20 frames = 2 seconds at 10fps)
    async def custom_generate_t2v(prompt: str, project_id: str, duration_seconds: float | None = None, **kwargs):
        call_kwargs = {**kwargs}
        if duration_seconds is not None:
            call_kwargs["duration_seconds"] = duration_seconds
        client.calls.append(("t2v", prompt, call_kwargs))
        media_name = f"media_{len(client.calls)}"
        path = client.output_dir / f"{media_name}.mp4"
        _write_test_video(path, (0, 0, 255), num_frames=20)
        client.current_media[media_name] = path
        return {"operations": [{"operation": {"name": media_name}}]}
    
    client.generate_text_to_video = custom_generate_t2v

    ffmpeg_calls = []

    def fake_run(cmd, check, capture_output):
        ffmpeg_calls.append(cmd)
        output_path = Path(cmd[-1])
        # Simulate trimmed output (10 frames = 1.0 second at 10fps)
        _write_test_video(output_path, (0, 0, 255), num_frames=10)
        
        class _Result:
            returncode = 0
        return _Result()

    import core.agent.flow_short_runner as flow_short_runner
    monkeypatch.setattr(flow_short_runner, "run", fake_run, raising=False)
    monkeypatch.setattr(flow_short_runner.shutil, "which", lambda name: "ffmpeg", raising=False)

    runner = FlowShortRunner(client_factory=lambda: client, output_dir=tmp_path)

    result = await runner.run(
        title="Trim Test",
        segments=[ShortSegmentSpec(prompt="long segment", duration_seconds=1.0)],
        prefer_speed_adjustment=False,
    )

    assert len(result.segments) == 1
    # Verify trim command was issued
    trim_cmd = [c for c in ffmpeg_calls if "-t" in c]
    assert len(trim_cmd) > 0
    assert "1.0" in str(trim_cmd[0])
    # Verify resulting segment metadata
    segment = result.segments[0]
    assert segment.target_duration_seconds == 1.0
    assert segment.actual_duration_seconds == 1.0  # Re-measured after trim


@pytest.mark.asyncio
async def test_composition_speeds_up_segments_for_timelapse(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Composition can speed up segments for timelapse feel."""
    from core.agent.flow_short_runner import FlowShortRunner, ShortSegmentSpec

    client = _FakeFlowClient(tmp_path)
    
    # Create a longer video
    async def custom_generate_t2v(prompt: str, project_id: str, duration_seconds: float | None = None, **kwargs):
        call_kwargs = {**kwargs}
        if duration_seconds is not None:
            call_kwargs["duration_seconds"] = duration_seconds
        client.calls.append(("t2v", prompt, call_kwargs))
        media_name = f"media_{len(client.calls)}"
        path = client.output_dir / f"{media_name}.mp4"
        _write_test_video(path, (0, 0, 255), num_frames=20)
        client.current_media[media_name] = path
        return {"operations": [{"operation": {"name": media_name}}]}
    
    client.generate_text_to_video = custom_generate_t2v

    ffmpeg_calls = []

    def fake_run(cmd, check, capture_output):
        ffmpeg_calls.append(cmd)
        output_path = Path(cmd[-1])
        _write_test_video(output_path, (0, 0, 255), num_frames=10)
        
        class _Result:
            returncode = 0
        return _Result()

    import core.agent.flow_short_runner as flow_short_runner
    monkeypatch.setattr(flow_short_runner, "run", fake_run, raising=False)
    monkeypatch.setattr(flow_short_runner.shutil, "which", lambda name: "ffmpeg", raising=False)

    runner = FlowShortRunner(client_factory=lambda: client, output_dir=tmp_path)

    result = await runner.run(
        title="Speed Test",
        segments=[ShortSegmentSpec(prompt="slow segment", duration_seconds=1.0, timelapse_speed=2.0)],
        prefer_speed_adjustment=True,
    )

    assert len(result.segments) == 1
    assert len(ffmpeg_calls) >= 1
    # Check that speed adjustment filter was used
    speed_cmd = [c for c in ffmpeg_calls if "setpts" in str(c)]
    assert len(speed_cmd) > 0
    assert "-filter:v" in speed_cmd[0]


@pytest.mark.asyncio
async def test_segment_spec_validates_timelapse_speed(tmp_path: Path) -> None:
    """ShortSegmentSpec validates timelapse_speed is positive."""
    from core.agent.flow_short_runner import ShortSegmentSpec

    with pytest.raises(ValueError, match="timelapse_speed must be positive"):
        ShortSegmentSpec(prompt="test", timelapse_speed=0.0)

    with pytest.raises(ValueError, match="timelapse_speed must be positive"):
        ShortSegmentSpec(prompt="test", timelapse_speed=-1.0)


@pytest.mark.asyncio
async def test_backward_compatibility_with_prompts(tmp_path: Path) -> None:
    """Original run(title, prompts) API still works with default values."""
    from core.agent.flow_short_runner import FlowShortRunner

    client = _FakeFlowClient(tmp_path)
    runner = FlowShortRunner(client_factory=lambda: client, output_dir=tmp_path)

    result = await runner.run(title="Legacy", prompts=["a", "b"])

    assert len(result.segments) == 2
    assert result.segments[0].prompt == "a"
    assert result.segments[1].prompt == "b"
    # Verify legacy path keeps default values
    for segment in result.segments:
        assert segment.applied_speed == 1.0
        assert segment.target_duration_seconds is None


@pytest.mark.asyncio
async def test_cannot_provide_both_prompts_and_segments(tmp_path: Path) -> None:
    """Cannot provide both prompts and segments."""
    from core.agent.flow_short_runner import FlowShortRunner, ShortSegmentSpec

    client = _FakeFlowClient(tmp_path)
    runner = FlowShortRunner(client_factory=lambda: client, output_dir=tmp_path)

    with pytest.raises(ValueError, match="Cannot provide both prompts and segments"):
        await runner.run(
            title="Test",
            prompts=["a"],
            segments=[ShortSegmentSpec(prompt="b")],
        )


@pytest.mark.asyncio
async def test_must_provide_either_prompts_or_segments(tmp_path: Path) -> None:
    """Must provide either prompts or segments."""
    from core.agent.flow_short_runner import FlowShortRunner

    client = _FakeFlowClient(tmp_path)
    runner = FlowShortRunner(client_factory=lambda: client, output_dir=tmp_path)

    with pytest.raises(ValueError, match="Either prompts or segments must be provided"):
        await runner.run(title="Test")


@pytest.mark.asyncio
async def test_total_duration_distributes_across_segments(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """total_duration_seconds distributes evenly when per-segment durations are absent."""
    from core.agent.flow_short_runner import FlowShortRunner, ShortSegmentSpec

    client = _FakeFlowClient(tmp_path)
    
    # Create videos with 30 frames = 3 seconds at 10fps
    async def custom_generate_t2v(prompt: str, project_id: str, duration_seconds: float | None = None, **kwargs):
        call_kwargs = {**kwargs}
        if duration_seconds is not None:
            call_kwargs["duration_seconds"] = duration_seconds
        client.calls.append(("t2v", prompt, call_kwargs))
        media_name = f"media_{len(client.calls)}"
        path = client.output_dir / f"{media_name}.mp4"
        _write_test_video(path, (0, 0, 255), num_frames=30)
        client.current_media[media_name] = path
        return {"operations": [{"operation": {"name": media_name}}]}
    
    async def custom_generate_i2v(prompt: str, project_id: str, start_image_path: str, duration_seconds: float | None = None, **kwargs):
        assert Path(start_image_path).exists()
        call_kwargs = {**kwargs}
        if duration_seconds is not None:
            call_kwargs["duration_seconds"] = duration_seconds
        client.calls.append(("i2v", prompt, call_kwargs))
        media_name = f"media_{len(client.calls)}"
        path = client.output_dir / f"{media_name}.mp4"
        _write_test_video(path, (0, 255, 0), num_frames=30)
        client.current_media[media_name] = path
        return {"operations": [{"operation": {"name": media_name}}]}
    
    client.generate_text_to_video = custom_generate_t2v
    client.generate_image_to_video = custom_generate_i2v

    ffmpeg_calls = []

    def fake_run(cmd, check, capture_output):
        ffmpeg_calls.append(cmd)
        output_path = Path(cmd[-1])
        # Simulate adjusted output (10 frames = 1.0 second at 10fps)
        _write_test_video(output_path, (0, 0, 255), num_frames=10)
        
        class _Result:
            returncode = 0
        return _Result()

    import core.agent.flow_short_runner as flow_short_runner
    monkeypatch.setattr(flow_short_runner, "run", fake_run, raising=False)
    monkeypatch.setattr(flow_short_runner.shutil, "which", lambda name: "ffmpeg", raising=False)

    runner = FlowShortRunner(client_factory=lambda: client, output_dir=tmp_path)

    result = await runner.run(
        title="Total Duration Test",
        segments=[
            ShortSegmentSpec(prompt="first"),
            ShortSegmentSpec(prompt="second"),
            ShortSegmentSpec(prompt="third"),
        ],
        total_duration_seconds=3.0,
        prefer_speed_adjustment=False,
    )

    assert len(result.segments) == 3
    # Each segment should target 1.0 second (3.0 / 3)
    for segment in result.segments:
        assert segment.target_duration_seconds == 1.0
