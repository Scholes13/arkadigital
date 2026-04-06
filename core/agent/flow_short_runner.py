"""Flow-backed short video runner for chained segment generation."""

from __future__ import annotations

import inspect
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from subprocess import CalledProcessError, run
from typing import Callable, Any

import cv2


# Soft cap for combined speed adjustment to avoid extreme timelapse artifacts
MAX_TIMELAPSE_SPEED = 8.0
# Minimum safe divisor to avoid division issues with extremely small speeds
MIN_SAFE_SPEED = 0.01


@dataclass
class ShortSegmentSpec:
    """Specification for a single video segment with timing control."""
    prompt: str
    duration_seconds: float | None = None
    timelapse_speed: float = 1.0

    def __post_init__(self) -> None:
        if self.timelapse_speed <= 0:
            raise ValueError("timelapse_speed must be positive")


@dataclass
class ShortSegmentResult:
    """Result of generating a single video segment."""
    index: int
    mode: str
    prompt: str
    video_path: str
    last_frame_path: str | None = None
    target_duration_seconds: float | None = None
    applied_speed: float = 1.0
    actual_duration_seconds: float | None = None

    @property
    def output_path(self) -> str:
        """Compatibility alias for callers that still expect output_path."""
        return self.video_path

    @property
    def duration_seconds(self) -> float:
        """Compatibility alias for callers that still expect duration_seconds."""
        return self.actual_duration_seconds or 0.0


@dataclass
class ShortRunResult:
    """Result of generating a complete short video with multiple segments."""
    title: str
    project_id: str
    segments: list[ShortSegmentResult] = field(default_factory=list)
    final_video_path: str = ""


class FlowShortRunner:
    """Orchestrates chained t2v->i2v video generation using Flow API."""
    
    def __init__(
        self,
        client_factory: Callable[[], Any] | None = None,
        output_dir: str | Path = "outputs/educational_shorts",
    ) -> None:
        self._client_factory = client_factory or self._default_client_factory
        self._output_dir = Path(output_dir)
        self._output_dir.mkdir(parents=True, exist_ok=True)

    async def run(
        self,
        title: str,
        prompts: list[str] | None = None,
        segments: list[ShortSegmentSpec] | None = None,
        total_duration_seconds: float | None = None,
        prefer_speed_adjustment: bool = True,
    ) -> ShortRunResult:
        """Generate a multi-segment short video from prompts or segment specs."""
        if prompts is None and segments is None:
            raise ValueError("Either prompts or segments must be provided")
        if prompts is not None and segments is not None:
            raise ValueError("Cannot provide both prompts and segments")
        if prompts is not None and not prompts:
            raise ValueError("prompts must not be empty")
        if segments is not None and not segments:
            raise ValueError("segments must not be empty")

        client = self._client_factory()
        close = getattr(client, "close", None)
        project_id = await client.create_project(title)
        results: list[ShortSegmentResult] = []
        start_image_path: str | None = None

        # Normalize input to segment specs
        if prompts is not None:
            segment_specs = [ShortSegmentSpec(prompt=p) for p in prompts]
        else:
            segment_specs = segments or []

        try:
            for index, spec in enumerate(segment_specs):
                if index == 0 or not start_image_path:
                    response = await self._generate_t2v(client, spec, project_id)
                    mode = "t2v"
                else:
                    response = await self._generate_i2v(client, spec, project_id, start_image_path)
                    mode = "i2v"

                media_name = self._extract_media_name(response)
                await client.wait_for_completion(media_name, project_id)
                video_path = await client.download_video(media_name, str(self._output_dir))
                
                # Measure actual duration
                actual_duration = self._get_video_duration(video_path)
                
                frame_path = self._extract_last_frame(
                    video_path,
                    self._output_dir / f"seg{index}_lastframe.png",
                )
                results.append(
                    ShortSegmentResult(
                        index=index,
                        mode=mode,
                        prompt=spec.prompt,
                        video_path=video_path,
                        last_frame_path=frame_path,
                        target_duration_seconds=spec.duration_seconds,
                        applied_speed=spec.timelapse_speed,
                        actual_duration_seconds=actual_duration,
                    )
                )
                start_image_path = frame_path

            # Apply timing adjustments if needed
            if total_duration_seconds is not None or any(s.duration_seconds for s in segment_specs):
                results = self._apply_timing_adjustments(
                    results,
                    segment_specs,
                    total_duration_seconds,
                    prefer_speed_adjustment,
                )

            final_path = self._compose_final_video(results, title)
            return ShortRunResult(
                title=title,
                project_id=project_id,
                segments=results,
                final_video_path=final_path,
            )
        finally:
            if callable(close):
                await close()

    async def _generate_t2v(self, client: Any, spec: ShortSegmentSpec, project_id: str) -> dict:
        """Generate text-to-video, passing duration hint if supported."""
        if spec.duration_seconds is not None and self._supports_duration_param(client.generate_text_to_video):
            return await client.generate_text_to_video(
                prompt=spec.prompt,
                project_id=project_id,
                duration_seconds=spec.duration_seconds,
            )
        return await client.generate_text_to_video(prompt=spec.prompt, project_id=project_id)

    async def _generate_i2v(
        self,
        client: Any,
        spec: ShortSegmentSpec,
        project_id: str,
        start_image_path: str,
    ) -> dict:
        """Generate image-to-video, passing duration hint if supported."""
        if spec.duration_seconds is not None and self._supports_duration_param(client.generate_image_to_video):
            return await client.generate_image_to_video(
                prompt=spec.prompt,
                project_id=project_id,
                start_image_path=start_image_path,
                duration_seconds=spec.duration_seconds,
            )
        return await client.generate_image_to_video(
            prompt=spec.prompt,
            project_id=project_id,
            start_image_path=start_image_path,
        )

    @staticmethod
    def _supports_duration_param(method: Any) -> bool:
        """Check if a method supports duration_seconds parameter."""
        try:
            sig = inspect.signature(method)
            return "duration_seconds" in sig.parameters
        except (ValueError, TypeError):
            return False

    @staticmethod
    def _get_video_duration(video_path: str) -> float:
        """Get video duration in seconds."""
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            return 0.0
        fps = cap.get(cv2.CAP_PROP_FPS) or 10.0
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        cap.release()
        return frame_count / fps if fps > 0 else 0.0

    def _apply_timing_adjustments(
        self,
        results: list[ShortSegmentResult],
        specs: list[ShortSegmentSpec],
        total_duration_seconds: float | None,
        prefer_speed_adjustment: bool,
    ) -> list[ShortSegmentResult]:
        """Apply timing adjustments to segments for timelapse pacing."""
        adjusted = []
        for result, spec in zip(results, specs):
            if spec.duration_seconds is None and total_duration_seconds is None:
                adjusted.append(result)
                continue

            target = spec.duration_seconds
            if target is None and total_duration_seconds is not None:
                target = total_duration_seconds / len(results)

            actual = result.actual_duration_seconds or 0.0
            if actual == 0.0 or target is None:
                adjusted.append(result)
                continue

            # Calculate required speed adjustment with soft cap
            speed_factor = actual / target if target > 0 else 1.0
            
            # Clamp spec.timelapse_speed to avoid division issues
            safe_spec_speed = max(spec.timelapse_speed, MIN_SAFE_SPEED)
            combined_speed = safe_spec_speed * speed_factor
            
            # Apply soft cap to avoid extreme timelapse artifacts
            if combined_speed > MAX_TIMELAPSE_SPEED:
                combined_speed = MAX_TIMELAPSE_SPEED
                # Recalculate speed_factor to respect the cap
                speed_factor = combined_speed / safe_spec_speed

            # Apply adjustment
            adjusted_path = self._adjust_segment_timing(
                result.video_path,
                combined_speed,
                target,
                prefer_speed_adjustment,
            )

            # Re-measure adjusted duration
            adjusted_duration = self._get_video_duration(adjusted_path)

            adjusted.append(
                ShortSegmentResult(
                    index=result.index,
                    mode=result.mode,
                    prompt=result.prompt,
                    video_path=adjusted_path,
                    last_frame_path=result.last_frame_path,
                    target_duration_seconds=target,
                    applied_speed=combined_speed,
                    actual_duration_seconds=adjusted_duration,
                )
            )
        return adjusted

    def _adjust_segment_timing(
        self,
        video_path: str,
        speed_factor: float,
        target_duration: float,
        prefer_speed_adjustment: bool,
    ) -> str:
        """Adjust segment timing via speed or trim."""
        ffmpeg_exe = self._resolve_ffmpeg_executable()
        if not ffmpeg_exe:
            return video_path

        output_path = Path(video_path).parent / f"{Path(video_path).stem}_adjusted.mp4"

        try:
            if prefer_speed_adjustment and speed_factor != 1.0:
                self._run_speed_adjustment(
                    ffmpeg_exe,
                    video_path,
                    output_path,
                    speed_factor,
                    preserve_audio=True,
                )
            else:
                # Trim to target duration
                run(
                    [
                        ffmpeg_exe,
                        "-y",
                        "-i",
                        video_path,
                        "-t",
                        str(target_duration),
                        "-c",
                        "copy",
                        str(output_path),
                    ],
                    check=True,
                    capture_output=True,
                )
        except CalledProcessError:
            # Clean up partial file on failure
            output_path.unlink(missing_ok=True)
            return video_path

        return str(output_path)

    def _run_speed_adjustment(
        self,
        ffmpeg_exe: str,
        video_path: str,
        output_path: Path,
        speed_factor: float,
        preserve_audio: bool,
    ) -> None:
        """Speed-adjust a segment while preserving audio when possible."""
        filter_expr = f"setpts={1.0/speed_factor}*PTS"
        command = [
            ffmpeg_exe,
            "-y",
            "-i",
            video_path,
            "-filter:v",
            filter_expr,
        ]
        if preserve_audio:
            command.extend(
                [
                    "-filter:a",
                    self._build_audio_tempo_filter(speed_factor),
                    "-map",
                    "0:v:0",
                    "-map",
                    "0:a?",
                    "-c:v",
                    "libx264",
                    "-c:a",
                    "aac",
                ]
            )
        else:
            command.append("-an")
        command.append(str(output_path))

        try:
            run(command, check=True, capture_output=True)
        except CalledProcessError:
            if not preserve_audio:
                raise
            output_path.unlink(missing_ok=True)
            fallback = command[:]
            fallback = [arg for arg in fallback if arg not in {"-filter:a", "-map", "0:v:0", "0:a?", "-c:v", "libx264", "-c:a", "aac"}]
            # Rebuild explicitly to avoid removing unrelated args by position.
            fallback = [
                ffmpeg_exe,
                "-y",
                "-i",
                video_path,
                "-filter:v",
                filter_expr,
                "-an",
                str(output_path),
            ]
            run(fallback, check=True, capture_output=True)

    @staticmethod
    def _build_audio_tempo_filter(speed_factor: float) -> str:
        """Build an atempo chain that keeps audio aligned with the video speed change."""
        remaining = max(speed_factor, MIN_SAFE_SPEED)
        factors: list[float] = []

        while remaining > 2.0:
            factors.append(2.0)
            remaining /= 2.0

        while remaining < 0.5:
            factors.append(0.5)
            remaining /= 0.5

        factors.append(remaining)
        return ",".join(f"atempo={factor:.5f}".rstrip("0").rstrip(".") for factor in factors)

    @staticmethod
    def _extract_media_name(response: dict) -> str:
        """Extract media name from Flow API response with validation."""
        try:
            return response["operations"][0]["operation"]["name"]
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(
                f"Malformed Flow API response: missing operations[0].operation.name. Response: {response}"
            ) from exc

    @staticmethod
    def _extract_last_frame(video_path: str, output_path: Path) -> str:
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            raise RuntimeError(f"Cannot open video: {video_path}")
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total_frames <= 0:
            cap.release()
            raise RuntimeError(f"Video has no frames: {video_path}")
        cap.set(cv2.CAP_PROP_POS_FRAMES, total_frames - 1)
        ok, frame = cap.read()
        cap.release()
        if not ok or frame is None:
            raise RuntimeError(f"Failed to read last frame from {video_path}")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(output_path), frame)
        return str(output_path)

    def _compose_final_video(self, segments: list[ShortSegmentResult], title: str) -> str:
        if len(segments) == 1:
            return segments[0].video_path
        ffmpeg_exe = self._resolve_ffmpeg_executable()
        if ffmpeg_exe:
            return self._compose_with_ffmpeg(ffmpeg_exe, segments, title)
        first = cv2.VideoCapture(segments[0].video_path)
        fps = first.get(cv2.CAP_PROP_FPS) or 10.0
        width = int(first.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(first.get(cv2.CAP_PROP_FRAME_HEIGHT))
        first.release()
        output_path = self._output_dir / f"{self._slug(title)}_final.mp4"
        writer = cv2.VideoWriter(
            str(output_path),
            cv2.VideoWriter_fourcc(*"mp4v"),
            fps,
            (width, height),
        )
        for segment in segments:
            cap = cv2.VideoCapture(segment.video_path)
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                if frame.shape[1] != width or frame.shape[0] != height:
                    frame = cv2.resize(frame, (width, height))
                writer.write(frame)
            cap.release()
        writer.release()
        return str(output_path)

    def _compose_with_ffmpeg(
        self,
        ffmpeg_exe: str,
        segments: list[ShortSegmentResult],
        title: str,
    ) -> str:
        output_path = self._output_dir / f"{self._slug(title)}_final.mp4"
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as handle:
            list_path = Path(handle.name)
            for segment in segments:
                segment_path = Path(segment.video_path).resolve().as_posix().replace("'", "'\\''")
                handle.write(f"file '{segment_path}'\n")
        try:
            run(
                [
                    ffmpeg_exe,
                    "-y",
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    str(list_path),
                    "-c",
                    "copy",
                    str(output_path),
                ],
                check=True,
                capture_output=True,
            )
            return str(output_path)
        finally:
            list_path.unlink(missing_ok=True)

    @staticmethod
    def _resolve_ffmpeg_executable() -> str | None:
        system_ffmpeg = shutil.which("ffmpeg")
        if system_ffmpeg:
            return system_ffmpeg
        try:
            import imageio_ffmpeg

            return imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            return None

    @staticmethod
    def _slug(title: str) -> str:
        return "_".join(part for part in "".join(c.lower() if c.isalnum() else " " for c in title).split()[:8]) or "short"

    @staticmethod
    def _default_client_factory() -> Any:
        from scripts.flow_api_client import FlowAPIClient

        return FlowAPIClient()
