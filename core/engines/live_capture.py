"""Live Stream Capture — buffer and extract segments from live streams.

Uses streamlink for HLS/DASH stream capture with a rolling buffer,
and provides segment extraction from the buffer for clip creation.
"""

from __future__ import annotations

import asyncio
import logging
import os
import tempfile
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class CaptureState(str, Enum):
    """State machine for live capture."""
    IDLE = "idle"
    CAPTURING = "capturing"
    PAUSED = "paused"
    STOPPED = "stopped"
    ERROR = "error"


@dataclass
class CaptureConfig:
    """Configuration for a live capture session."""
    url: str
    buffer_minutes: int = 5
    output_dir: str = ""
    quality: str = "best"          # streamlink quality selector
    segment_duration: int = 10     # seconds per HLS segment
    max_buffer_mb: int = 500       # max buffer size before rotation
    cookies_file: str | None = None


@dataclass
class CaptureSession:
    """State of an active capture session."""
    session_id: str
    config: CaptureConfig
    state: CaptureState = CaptureState.IDLE
    started_at: float = 0.0
    buffer_files: list[str] = field(default_factory=list)
    total_bytes: int = 0
    total_duration: float = 0.0
    error: str | None = None


@dataclass
class BufferSegment:
    """A segment extracted from the capture buffer."""
    file_path: str
    start_offset: float    # seconds from capture start
    duration: float        # seconds
    filesize_bytes: int


class LiveCapture:
    """Manages live stream capture with a rolling buffer.

    Usage::

        capture = LiveCapture(buffer_minutes=5, output_dir="/tmp/live")
        session = await capture.start_capture("https://twitch.tv/channel")
        # ... time passes ...
        segment = await capture.get_buffer_segment(session.session_id, 0, 30)
        await capture.stop_capture(session.session_id)
    """

    def __init__(
        self,
        buffer_minutes: int = 5,
        output_dir: str | None = None,
        quality: str = "best",
    ) -> None:
        self.buffer_minutes = buffer_minutes
        self.output_dir = output_dir or tempfile.mkdtemp(prefix="arka_live_")
        self.quality = quality
        self._sessions: dict[str, CaptureSession] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        os.makedirs(self.output_dir, exist_ok=True)

    # -- public API ----------------------------------------------------------

    async def start_capture(
        self,
        url: str,
        *,
        buffer_minutes: int | None = None,
        quality: str | None = None,
        session_id: str | None = None,
    ) -> CaptureSession:
        """Start capturing a live stream.

        Parameters
        ----------
        url : str
            Live stream URL (YouTube, Twitch, etc.).
        buffer_minutes : int, optional
            Override instance default.
        quality : str, optional
            Streamlink quality selector.
        session_id : str, optional
            Custom session ID. Auto-generated if omitted.

        Returns
        -------
        CaptureSession
        """
        sid = session_id or f"live_{int(time.time() * 1000)}"
        buf_min = buffer_minutes or self.buffer_minutes
        qual = quality or self.quality

        session_dir = os.path.join(self.output_dir, sid)
        os.makedirs(session_dir, exist_ok=True)

        config = CaptureConfig(
            url=url,
            buffer_minutes=buf_min,
            output_dir=session_dir,
            quality=qual,
        )

        session = CaptureSession(
            session_id=sid,
            config=config,
            state=CaptureState.CAPTURING,
            started_at=time.time(),
        )
        self._sessions[sid] = session

        # Launch background capture task
        task = asyncio.create_task(self._capture_loop(session))
        self._tasks[sid] = task

        logger.info("Started live capture session %s for %s", sid, url)
        return session

    async def stop_capture(self, session_id: str) -> CaptureSession:
        """Stop an active capture session.

        Returns
        -------
        CaptureSession
            The final session state.
        """
        session = self._sessions.get(session_id)
        if session is None:
            raise ValueError(f"Unknown session: {session_id}")

        session.state = CaptureState.STOPPED

        # Cancel background task
        task = self._tasks.pop(session_id, None)
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

        logger.info(
            "Stopped capture session %s (%.1fs captured)",
            session_id, session.total_duration,
        )
        return session

    async def get_buffer_segment(
        self,
        session_id: str,
        start_offset: float,
        duration: float,
    ) -> BufferSegment:
        """Extract a segment from the capture buffer.

        Uses ffmpeg to cut from the buffer files.

        Parameters
        ----------
        session_id : str
        start_offset : float
            Seconds from capture start.
        duration : float
            Segment length in seconds.

        Returns
        -------
        BufferSegment
        """
        session = self._sessions.get(session_id)
        if session is None:
            raise ValueError(f"Unknown session: {session_id}")

        if not session.buffer_files:
            raise ValueError(f"No buffer data for session {session_id}")

        output_path = os.path.join(
            session.config.output_dir,
            f"segment_{int(start_offset)}_{int(duration)}.mp4"
        )

        # Use ffmpeg to extract segment from buffer
        await self._extract_segment(
            buffer_files=session.buffer_files,
            start_offset=start_offset,
            duration=duration,
            output_path=output_path,
        )

        filesize = os.path.getsize(output_path) if os.path.exists(output_path) else 0

        return BufferSegment(
            file_path=output_path,
            start_offset=start_offset,
            duration=duration,
            filesize_bytes=filesize,
        )

    def get_session(self, session_id: str) -> CaptureSession | None:
        """Get the state of a capture session."""
        return self._sessions.get(session_id)

    def get_active_sessions(self) -> list[CaptureSession]:
        """List all active capture sessions."""
        return [
            s for s in self._sessions.values()
            if s.state == CaptureState.CAPTURING
        ]

    async def check_stream_available(self, url: str) -> bool:
        """Check if a stream URL is currently live.

        Returns True if the stream can be opened.
        """
        try:
            available = await asyncio.to_thread(self._check_streamlink, url)
            return available
        except Exception:
            return False

    # -- internal capture logic ----------------------------------------------

    async def _capture_loop(self, session: CaptureSession) -> None:
        """Background task that captures stream data into buffer files."""
        config = session.config
        try:
            buffer_path = os.path.join(config.output_dir, "buffer.ts")
            session.buffer_files.append(buffer_path)

            # Use streamlink to pipe stream data to file
            await self._run_streamlink(
                url=config.url,
                quality=config.quality,
                output_path=buffer_path,
                max_duration=config.buffer_minutes * 60,
                session=session,
            )
        except asyncio.CancelledError:
            logger.info("Capture loop cancelled for %s", session.session_id)
            raise
        except Exception as e:
            session.state = CaptureState.ERROR
            session.error = str(e)
            logger.error("Capture error for %s: %s", session.session_id, e)

    async def _run_streamlink(
        self,
        url: str,
        quality: str,
        output_path: str,
        max_duration: int,
        session: CaptureSession,
    ) -> None:
        """Run streamlink as a subprocess to capture stream data."""
        cmd = [
            "streamlink",
            "--output", output_path,
            "--force",
            url,
            quality,
        ]

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )

        try:
            await asyncio.wait_for(proc.wait(), timeout=max_duration)
        except asyncio.TimeoutError:
            proc.terminate()
            await proc.wait()

        if os.path.exists(output_path):
            session.total_bytes = os.path.getsize(output_path)
            session.total_duration = min(
                max_duration, time.time() - session.started_at
            )

    async def _extract_segment(
        self,
        buffer_files: list[str],
        start_offset: float,
        duration: float,
        output_path: str,
    ) -> None:
        """Extract a segment from buffer files using ffmpeg."""
        # Use the first available buffer file
        input_file = buffer_files[0]
        if not os.path.exists(input_file):
            raise FileNotFoundError(f"Buffer file missing: {input_file}")

        cmd = [
            "ffmpeg", "-y",
            "-ss", str(start_offset),
            "-i", input_file,
            "-t", str(duration),
            "-c", "copy",
            "-movflags", "+faststart",
            output_path,
        ]

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await proc.communicate()

        if proc.returncode != 0:
            raise RuntimeError(
                f"ffmpeg segment extraction failed: {stderr.decode()}"
            )

    @staticmethod
    def _check_streamlink(url: str) -> bool:
        """Check stream availability via streamlink (blocking)."""
        try:
            import streamlink
            streams = streamlink.streams(url)
            return len(streams) > 0
        except Exception:
            return False
