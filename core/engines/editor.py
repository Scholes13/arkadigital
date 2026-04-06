"""FFmpeg Video Editor — crop, transitions, captions, watermark, trim.

All operations use ffmpeg-python (or subprocess ffmpeg) for reliable
cross-platform video processing.  Methods return the output file path
and build ffmpeg filter graphs programmatically.
"""

from __future__ import annotations

import asyncio
import glob
import logging
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class EditResult:
    """Outcome of a video editing operation."""
    output_path: str
    duration: float
    filesize_bytes: int
    filters_applied: list[str]


class VideoEditor:
    """FFmpeg-based video editor for short-form content creation.

    Usage::

        editor = VideoEditor(output_dir="/tmp/edits")
        result = await editor.crop_vertical("input.mp4", aspect="9:16")
        result = await editor.add_subtitles("input.mp4", "subs.srt")
        result = await editor.trim("input.mp4", start=10, duration=30)
    """

    def __init__(self, output_dir: str | None = None) -> None:
        self.output_dir = output_dir or tempfile.mkdtemp(prefix="arka_edit_")
        os.makedirs(self.output_dir, exist_ok=True)
        self._ffmpeg_bin = self._resolve_binary("ffmpeg")
        self._ffprobe_bin = self._resolve_binary("ffprobe")

    # -- public API ----------------------------------------------------------

    async def crop_vertical(
        self,
        input_path: str,
        output_path: str | None = None,
        *,
        aspect: str = "9:16",
        method: str = "center",
    ) -> EditResult:
        """Crop video to vertical aspect ratio.

        Parameters
        ----------
        input_path : str
        output_path : str, optional
        aspect : str
            Target aspect ratio (e.g. "9:16", "3:4").
        method : str
            Crop anchor: "center", "left", "right".
        """
        out = output_path or self._auto_output(input_path, "crop")
        probe = await self.probe(input_path)
        w, h = probe["width"], probe["height"]

        crop_filter = self._build_crop_filter(w, h, aspect, method)

        cmd = [
            self._ffmpeg_bin, "-y",
            "-i", input_path,
            "-vf", crop_filter,
            "-c:a", "copy",
            "-movflags", "+faststart",
            out,
        ]
        await self._run_ffmpeg(cmd)
        return self._build_result(out, [f"crop({aspect}, {method})"])

    async def normalize_vertical(
        self,
        input_path: str,
        output_path: str | None = None,
        *,
        aspect: str = "9:16",
        width: int = 720,
        height: int = 1280,
        method: str = "center",
        fps: int = 30,
    ) -> EditResult:
        """Normalize a video into a vertical short baseline.

        Crops the source to the requested aspect ratio, scales it to the
        target resolution, and enforces a stable output fps.
        """
        out = output_path or self._auto_output(input_path, "vertical")
        probe = await self.probe(input_path)
        crop_filter = self._build_crop_filter(
            probe["width"],
            probe["height"],
            aspect,
            method,
        )
        filter_chain = f"{crop_filter},scale={width}:{height},fps={fps},format=yuv420p"

        temp_out = out
        if os.path.abspath(input_path) == os.path.abspath(out):
            stem = Path(out).stem
            suffix = Path(out).suffix or ".mp4"
            temp_out = str(Path(out).with_name(f"{stem}_normalized{suffix}"))

        cmd = [
            self._ffmpeg_bin, "-y",
            "-i", input_path,
            "-vf", filter_chain,
            "-c:a", "copy",
            "-movflags", "+faststart",
            temp_out,
        ]
        await self._run_ffmpeg(cmd)

        if temp_out != out:
            os.replace(temp_out, out)

        return self._build_result(out, [f"normalize_vertical({width}x{height})"])

    async def add_subtitles(
        self,
        input_path: str,
        srt_path: str,
        output_path: str | None = None,
        *,
        font_size: int = 24,
        font_color: str = "white",
        outline_color: str = "black",
        margin_v: int = 50,
    ) -> EditResult:
        """Burn-in subtitles from SRT file.

        Parameters
        ----------
        input_path : str
        srt_path : str
            Path to .srt subtitle file.
        output_path : str, optional
        font_size : int
        font_color : str
        outline_color : str
        margin_v : int
            Vertical margin from bottom.
        """
        out = output_path or self._auto_output(input_path, "subs")
        # Escape path for ffmpeg subtitles filter (Windows backslashes)
        srt_escaped = srt_path.replace("\\", "/").replace(":", "\\:")

        sub_filter = (
            f"subtitles='{srt_escaped}':force_style="
            f"'FontSize={font_size},PrimaryColour=&H00FFFFFF,"
            f"OutlineColour=&H00000000,MarginV={margin_v}'"
        )
        cmd = [
            self._ffmpeg_bin, "-y",
            "-i", input_path,
            "-vf", sub_filter,
            "-c:a", "copy",
            "-movflags", "+faststart",
            out,
        ]
        await self._run_ffmpeg(cmd)
        return self._build_result(out, ["subtitles"])

    async def add_transition(
        self,
        inputs: list[str],
        output_path: str | None = None,
        *,
        transition_type: str = "crossfade",
        transition_duration: float = 0.5,
    ) -> EditResult:
        """Concatenate multiple videos with crossfade transitions.

        Parameters
        ----------
        inputs : list[str]
            List of input video paths.
        output_path : str, optional
        transition_type : str
            FFmpeg xfade transition name.
        transition_duration : float
            Transition duration in seconds.
        """
        if len(inputs) < 2:
            raise ValueError("Need at least 2 inputs for transitions")

        out = output_path or self._auto_output(inputs[0], "transition")

        # Build xfade filter chain
        filter_parts = []
        input_args = []
        for inp in inputs:
            input_args.extend(["-i", inp])

        # Get durations for offset calculation
        offsets: list[float] = []
        cumulative = 0.0
        for i, inp in enumerate(inputs[:-1]):
            probe = await self.probe(inp)
            dur = probe["duration"]
            offset = cumulative + dur - transition_duration
            offsets.append(offset)
            cumulative = offset  # Next segment starts at the crossfade point

        # Build xfade chain
        if len(inputs) == 2:
            filter_complex = (
                f"[0:v][1:v]xfade=transition={transition_type}:"
                f"duration={transition_duration}:offset={offsets[0]}[v]"
            )
        else:
            # Chain multiple xfade filters
            parts = []
            prev = "[0:v]"
            for i in range(len(inputs) - 1):
                next_input = f"[{i+1}:v]"
                out_label = f"[v{i}]" if i < len(inputs) - 2 else "[v]"
                parts.append(
                    f"{prev}{next_input}xfade=transition={transition_type}:"
                    f"duration={transition_duration}:offset={offsets[i]}{out_label}"
                )
                prev = out_label
            filter_complex = ";".join(parts)

        cmd = [
            self._ffmpeg_bin, "-y",
            *input_args,
            "-filter_complex", filter_complex,
            "-map", "[v]",
            "-c:a", "copy",
            "-movflags", "+faststart",
            out,
        ]
        await self._run_ffmpeg(cmd)
        return self._build_result(out, [f"xfade({transition_type})"])

    async def add_watermark(
        self,
        input_path: str,
        watermark_path: str,
        output_path: str | None = None,
        *,
        position: str = "bottom_right",
        opacity: float = 0.7,
        scale: float = 0.15,
    ) -> EditResult:
        """Overlay a watermark image on the video.

        Parameters
        ----------
        input_path : str
        watermark_path : str
            Path to watermark image (PNG with transparency recommended).
        output_path : str, optional
        position : str
            "top_left", "top_right", "bottom_left", "bottom_right", "center".
        opacity : float
            0.0-1.0 watermark opacity.
        scale : float
            Watermark scale relative to video width.
        """
        out = output_path or self._auto_output(input_path, "wm")
        overlay_pos = self._watermark_position(position)
        wm_scale = f"scale=iw*{scale}:-1"

        filter_complex = (
            f"[1:v]{wm_scale},format=rgba,colorchannelmixer=aa={opacity}[wm];"
            f"[0:v][wm]overlay={overlay_pos}[v]"
        )
        cmd = [
            self._ffmpeg_bin, "-y",
            "-i", input_path,
            "-i", watermark_path,
            "-filter_complex", filter_complex,
            "-map", "[v]",
            "-map", "0:a?",
            "-c:a", "copy",
            "-movflags", "+faststart",
            out,
        ]
        await self._run_ffmpeg(cmd)
        return self._build_result(out, [f"watermark({position})"])

    async def add_audio_track(
        self,
        input_path: str,
        audio_path: str,
        output_path: str | None = None,
        *,
        mix_volume: float = 0.3,
        loop_audio: bool = True,
    ) -> EditResult:
        """Mix an audio track (e.g. background music) with the video.

        Parameters
        ----------
        input_path : str
        audio_path : str
        output_path : str, optional
        mix_volume : float
            Volume of the added audio track (0.0-1.0).
        loop_audio : bool
            Whether to loop the audio if shorter than video.
        """
        out = output_path or self._auto_output(input_path, "audio")

        input_args = ["-i", input_path]
        if loop_audio:
            input_args.extend(["-stream_loop", "-1", "-i", audio_path])
        else:
            input_args.extend(["-i", audio_path])

        filter_complex = (
            f"[0:a]volume=1.0[a0];"
            f"[1:a]volume={mix_volume}[a1];"
            f"[a0][a1]amix=inputs=2:duration=first[a]"
        )
        cmd = [
            self._ffmpeg_bin, "-y",
            *input_args,
            "-filter_complex", filter_complex,
            "-map", "0:v",
            "-map", "[a]",
            "-c:v", "copy",
            "-movflags", "+faststart",
            "-shortest",
            out,
        ]
        await self._run_ffmpeg(cmd)
        return self._build_result(out, [f"audio_mix(vol={mix_volume})"])

    async def trim(
        self,
        input_path: str,
        output_path: str | None = None,
        *,
        start: float = 0,
        duration: float | None = None,
        end: float | None = None,
    ) -> EditResult:
        """Trim / cut a segment from a video.

        Parameters
        ----------
        input_path : str
        output_path : str, optional
        start : float
            Start time in seconds.
        duration : float, optional
            Length of the segment. Either duration or end must be given.
        end : float, optional
            End time in seconds.
        """
        if duration is None and end is None:
            raise ValueError("Either duration or end must be specified")

        out = output_path or self._auto_output(input_path, "trim")

        cmd = [
            self._ffmpeg_bin, "-y",
            "-ss", str(start),
            "-i", input_path,
        ]
        if duration is not None:
            cmd.extend(["-t", str(duration)])
        elif end is not None:
            cmd.extend(["-t", str(end - start)])

        cmd.extend([
            "-c", "copy",
            "-movflags", "+faststart",
            out,
        ])
        await self._run_ffmpeg(cmd)

        actual_dur = duration or (end - start if end else 0)
        return self._build_result(out, [f"trim({start}-{start+actual_dur})"])

    async def concat(
        self,
        inputs: list[str],
        output_path: str | None = None,
    ) -> EditResult:
        """Simple concatenation without transitions.

        Uses the concat demuxer for fast lossless concat when possible.
        """
        if not inputs:
            raise ValueError("No inputs provided")

        out = output_path or self._auto_output(inputs[0], "concat")

        # Write concat list file
        list_path = os.path.join(self.output_dir, "_concat_list.txt")
        with open(list_path, "w") as f:
            for inp in inputs:
                # Escape single quotes and use forward slashes
                safe = inp.replace("\\", "/").replace("'", "'\\''")
                f.write(f"file '{safe}'\n")

        cmd = [
            self._ffmpeg_bin, "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", list_path,
            "-c", "copy",
            "-movflags", "+faststart",
            out,
        ]
        await self._run_ffmpeg(cmd)
        return self._build_result(out, [f"concat({len(inputs)} files)"])

    async def probe(self, input_path: str) -> dict[str, Any]:
        """Get video metadata via ffprobe.

        Returns dict with keys: width, height, duration, fps, codec, audio_codec.
        """
        cmd = [
            self._ffprobe_bin,
            "-v", "quiet",
            "-print_format", "json",
            "-show_streams",
            "-show_format",
            input_path,
        ]

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()

        if proc.returncode != 0:
            raise RuntimeError(f"ffprobe failed: {stderr.decode()}")

        import json
        data = json.loads(stdout.decode())

        video_stream = next(
            (s for s in data.get("streams", []) if s.get("codec_type") == "video"),
            {},
        )
        audio_stream = next(
            (s for s in data.get("streams", []) if s.get("codec_type") == "audio"),
            {},
        )
        fmt = data.get("format", {})

        # Parse fps from r_frame_rate (e.g. "30/1")
        fps_str = video_stream.get("r_frame_rate", "0/1")
        try:
            num, den = fps_str.split("/")
            fps = round(int(num) / int(den), 2)
        except (ValueError, ZeroDivisionError):
            fps = 0.0

        return {
            "width": int(video_stream.get("width", 0)),
            "height": int(video_stream.get("height", 0)),
            "duration": float(fmt.get("duration", video_stream.get("duration", 0))),
            "fps": fps,
            "codec": video_stream.get("codec_name", ""),
            "audio_codec": audio_stream.get("codec_name", ""),
            "bitrate": int(fmt.get("bit_rate", 0)),
            "filesize": int(fmt.get("size", 0)),
        }

    # -- filter builders -----------------------------------------------------

    @staticmethod
    def _build_crop_filter(
        width: int, height: int, aspect: str, method: str = "center"
    ) -> str:
        """Build an ffmpeg crop filter string.

        Parameters
        ----------
        width : int
            Source video width.
        height : int
            Source video height.
        aspect : str
            Target aspect ratio, e.g. "9:16".
        method : str
            "center", "left", or "right".

        Returns
        -------
        str
            ffmpeg filter string like ``"crop=607:1080:656:0"``.
        """
        aw, ah = map(int, aspect.split(":"))
        target_ratio = aw / ah
        source_ratio = width / height

        if source_ratio > target_ratio:
            # Wider than target: crop width
            new_w = int(height * target_ratio)
            new_h = height
            if method == "center":
                x = (width - new_w) // 2
            elif method == "left":
                x = 0
            else:  # right
                x = width - new_w
            y = 0
        else:
            # Taller than target: crop height
            new_w = width
            new_h = int(width / target_ratio)
            x = 0
            if method == "center":
                y = (height - new_h) // 2
            else:
                y = 0

        return f"crop={new_w}:{new_h}:{x}:{y}"

    @staticmethod
    def _watermark_position(position: str) -> str:
        """Convert position name to ffmpeg overlay coordinates."""
        positions = {
            "top_left": "10:10",
            "top_right": "W-w-10:10",
            "bottom_left": "10:H-h-10",
            "bottom_right": "W-w-10:H-h-10",
            "center": "(W-w)/2:(H-h)/2",
        }
        return positions.get(position, positions["bottom_right"])

    # -- internal helpers ----------------------------------------------------

    def _auto_output(self, input_path: str, suffix: str) -> str:
        stem = Path(input_path).stem
        return str(Path(self.output_dir) / f"{stem}_{suffix}.mp4")

    @staticmethod
    def _resolve_binary(name: str) -> str:
        resolved = shutil.which(name)
        if resolved:
            return resolved

        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        candidates: list[str] = []
        if local_app_data:
            candidates.append(
                os.path.join(local_app_data, "Microsoft", "WinGet", "Links", f"{name}.exe")
            )
            candidates.extend(
                sorted(
                    glob.glob(
                        os.path.join(
                            local_app_data,
                            "Microsoft",
                            "WinGet",
                            "Packages",
                            "Gyan.FFmpeg.Essentials_Microsoft.Winget.Source_8wekyb3d8bbwe",
                            "ffmpeg-*-essentials_build",
                            "bin",
                            f"{name}.exe",
                        )
                    ),
                    reverse=True,
                )
            )

        for candidate in candidates:
            if os.path.exists(candidate):
                return candidate

        return name

    def _build_result(
        self, output_path: str, filters: list[str]
    ) -> EditResult:
        filesize = os.path.getsize(output_path) if os.path.exists(output_path) else 0
        return EditResult(
            output_path=output_path,
            duration=0.0,  # caller can probe if needed
            filesize_bytes=filesize,
            filters_applied=filters,
        )

    @staticmethod
    async def _run_ffmpeg(cmd: list[str]) -> None:
        """Run an ffmpeg command as a subprocess."""
        logger.debug("Running: %s", " ".join(cmd))
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()

        if proc.returncode != 0:
            raise RuntimeError(
                f"ffmpeg failed (exit {proc.returncode}): {stderr.decode()}"
            )

    async def extract_frame(
        self,
        input_path: str,
        output_path: str | None = None,
        *,
        timestamp: float | None = None,
        last_frame: bool = False,
    ) -> str:
        """Extract a single frame from a video file.

        Parameters
        ----------
        input_path : str
            Path to the source video file.
        output_path : str, optional
            Where to save the image.  Defaults to ``<stem>_frame.png``
            in *output_dir*.
        timestamp : float, optional
            Time in seconds to extract the frame at.  Ignored when
            *last_frame* is ``True``.
        last_frame : bool
            If ``True``, extract the very last frame of the video.
            Uses ``ffprobe`` to determine the duration first.

        Returns
        -------
        str
            Absolute path to the extracted image file (PNG).
        """
        out = output_path or str(
            Path(self.output_dir) / f"{Path(input_path).stem}_frame.png"
        )
        os.makedirs(os.path.dirname(out) or ".", exist_ok=True)

        if last_frame:
            probe = await self.probe(input_path)
            duration = probe["duration"]
            # Seek to a tiny bit before the end to grab the final frame
            seek = max(0.0, duration - 0.05)
        elif timestamp is not None:
            seek = timestamp
        else:
            seek = 0.0

        cmd = [
            self._ffmpeg_bin, "-y",
            "-ss", str(seek),
            "-i", input_path,
            "-frames:v", "1",
            "-q:v", "2",       # high-quality JPEG / lossless PNG
            out,
        ]
        await self._run_ffmpeg(cmd)
        return out

