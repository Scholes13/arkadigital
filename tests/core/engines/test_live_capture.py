"""Tests for LiveCapture.

All external dependencies (streamlink, ffmpeg) are mocked.
Tests verify session management, state machine, and config logic.
"""

import asyncio
import os
import pytest
from unittest.mock import AsyncMock, patch, MagicMock

from core.engines.live_capture import (
    LiveCapture,
    CaptureConfig,
    CaptureSession,
    CaptureState,
    BufferSegment,
)


# ---------------------------------------------------------------------------
# Dataclass tests
# ---------------------------------------------------------------------------

class TestCaptureConfig:
    def test_defaults(self):
        c = CaptureConfig(url="https://twitch.tv/test")
        assert c.buffer_minutes == 5
        assert c.quality == "best"
        assert c.max_buffer_mb == 500

    def test_custom(self):
        c = CaptureConfig(
            url="https://youtube.com/live/x",
            buffer_minutes=10,
            quality="720p",
        )
        assert c.buffer_minutes == 10
        assert c.quality == "720p"


class TestCaptureState:
    def test_all_states(self):
        assert CaptureState.IDLE == "idle"
        assert CaptureState.CAPTURING == "capturing"
        assert CaptureState.PAUSED == "paused"
        assert CaptureState.STOPPED == "stopped"
        assert CaptureState.ERROR == "error"


class TestCaptureSession:
    def test_defaults(self):
        config = CaptureConfig(url="https://x")
        s = CaptureSession(session_id="s1", config=config)
        assert s.state == CaptureState.IDLE
        assert s.buffer_files == []
        assert s.total_bytes == 0
        assert s.error is None


# ---------------------------------------------------------------------------
# LiveCapture init
# ---------------------------------------------------------------------------

class TestLiveCaptureInit:
    def test_default_values(self):
        cap = LiveCapture()
        assert cap.buffer_minutes == 5
        assert cap.quality == "best"
        assert os.path.exists(cap.output_dir)

    def test_custom_values(self, tmp_path):
        cap = LiveCapture(
            buffer_minutes=10,
            output_dir=str(tmp_path / "live"),
            quality="720p",
        )
        assert cap.buffer_minutes == 10
        assert cap.quality == "720p"
        assert os.path.exists(cap.output_dir)


# ---------------------------------------------------------------------------
# Session management
# ---------------------------------------------------------------------------

class TestStartCapture:
    @pytest.mark.asyncio
    async def test_start_creates_session(self, tmp_path):
        cap = LiveCapture(output_dir=str(tmp_path))
        with patch.object(cap, "_capture_loop", new_callable=AsyncMock):
            session = await cap.start_capture(
                "https://twitch.tv/test", session_id="test1"
            )
        assert session.session_id == "test1"
        assert session.state == CaptureState.CAPTURING
        assert session.started_at > 0

        # Cleanup
        await cap.stop_capture("test1")

    @pytest.mark.asyncio
    async def test_start_creates_session_dir(self, tmp_path):
        cap = LiveCapture(output_dir=str(tmp_path))
        with patch.object(cap, "_capture_loop", new_callable=AsyncMock):
            session = await cap.start_capture(
                "https://twitch.tv/x", session_id="sess2"
            )
        assert os.path.exists(os.path.join(str(tmp_path), "sess2"))
        await cap.stop_capture("sess2")

    @pytest.mark.asyncio
    async def test_start_auto_session_id(self, tmp_path):
        cap = LiveCapture(output_dir=str(tmp_path))
        with patch.object(cap, "_capture_loop", new_callable=AsyncMock):
            session = await cap.start_capture("https://twitch.tv/x")
        assert session.session_id.startswith("live_")
        await cap.stop_capture(session.session_id)

    @pytest.mark.asyncio
    async def test_start_override_buffer_minutes(self, tmp_path):
        cap = LiveCapture(output_dir=str(tmp_path), buffer_minutes=5)
        with patch.object(cap, "_capture_loop", new_callable=AsyncMock):
            session = await cap.start_capture(
                "https://twitch.tv/x",
                buffer_minutes=15,
                session_id="s1",
            )
        assert session.config.buffer_minutes == 15
        await cap.stop_capture("s1")


class TestStopCapture:
    @pytest.mark.asyncio
    async def test_stop_sets_state(self, tmp_path):
        cap = LiveCapture(output_dir=str(tmp_path))
        with patch.object(cap, "_capture_loop", new_callable=AsyncMock):
            session = await cap.start_capture(
                "https://twitch.tv/x", session_id="s1"
            )
        result = await cap.stop_capture("s1")
        assert result.state == CaptureState.STOPPED

    @pytest.mark.asyncio
    async def test_stop_unknown_session(self, tmp_path):
        cap = LiveCapture(output_dir=str(tmp_path))
        with pytest.raises(ValueError, match="Unknown session"):
            await cap.stop_capture("nonexistent")


class TestGetSession:
    @pytest.mark.asyncio
    async def test_get_existing(self, tmp_path):
        cap = LiveCapture(output_dir=str(tmp_path))
        with patch.object(cap, "_capture_loop", new_callable=AsyncMock):
            await cap.start_capture("https://twitch.tv/x", session_id="s1")
        s = cap.get_session("s1")
        assert s is not None
        assert s.session_id == "s1"
        await cap.stop_capture("s1")

    def test_get_nonexistent(self):
        cap = LiveCapture()
        assert cap.get_session("nope") is None


class TestGetActiveSessions:
    @pytest.mark.asyncio
    async def test_lists_only_active(self, tmp_path):
        cap = LiveCapture(output_dir=str(tmp_path))
        with patch.object(cap, "_capture_loop", new_callable=AsyncMock):
            await cap.start_capture("https://x/1", session_id="s1")
            await cap.start_capture("https://x/2", session_id="s2")
        await cap.stop_capture("s1")

        active = cap.get_active_sessions()
        assert len(active) == 1
        assert active[0].session_id == "s2"
        await cap.stop_capture("s2")


class TestGetBufferSegment:
    @pytest.mark.asyncio
    async def test_no_buffer_raises(self, tmp_path):
        cap = LiveCapture(output_dir=str(tmp_path))
        with patch.object(cap, "_capture_loop", new_callable=AsyncMock):
            await cap.start_capture("https://x", session_id="s1")
        # Clear buffer files
        cap._sessions["s1"].buffer_files = []
        with pytest.raises(ValueError, match="No buffer data"):
            await cap.get_buffer_segment("s1", 0, 10)
        await cap.stop_capture("s1")

    @pytest.mark.asyncio
    async def test_unknown_session_raises(self, tmp_path):
        cap = LiveCapture(output_dir=str(tmp_path))
        with pytest.raises(ValueError, match="Unknown session"):
            await cap.get_buffer_segment("nope", 0, 10)

    @pytest.mark.asyncio
    async def test_extract_segment_calls_ffmpeg(self, tmp_path):
        cap = LiveCapture(output_dir=str(tmp_path))
        with patch.object(cap, "_capture_loop", new_callable=AsyncMock):
            session = await cap.start_capture("https://x", session_id="s1")

        # Create a fake buffer file
        buf_path = os.path.join(session.config.output_dir, "buffer.ts")
        session.buffer_files = [buf_path]
        with open(buf_path, "wb") as f:
            f.write(b"\x00" * 1024)

        # Mock _extract_segment to create the output file
        async def _mock_extract(buffer_files, start_offset, duration, output_path):
            with open(output_path, "wb") as f:
                f.write(b"\x00" * 512)

        with patch.object(cap, "_extract_segment", side_effect=_mock_extract):
            seg = await cap.get_buffer_segment("s1", 0, 10)

        assert isinstance(seg, BufferSegment)
        assert seg.duration == 10
        assert seg.start_offset == 0
        assert seg.filesize_bytes == 512
        await cap.stop_capture("s1")


class TestCheckStreamAvailable:
    @pytest.mark.asyncio
    async def test_available(self):
        cap = LiveCapture()
        with patch.object(
            cap, "_check_streamlink", return_value=True
        ):
            result = await cap.check_stream_available("https://twitch.tv/x")
        assert result is True

    @pytest.mark.asyncio
    async def test_unavailable(self):
        cap = LiveCapture()
        with patch.object(
            cap, "_check_streamlink", return_value=False
        ):
            result = await cap.check_stream_available("https://twitch.tv/offline")
        assert result is False

    @pytest.mark.asyncio
    async def test_exception_returns_false(self):
        cap = LiveCapture()
        with patch.object(
            cap, "_check_streamlink", side_effect=Exception("fail")
        ):
            result = await cap.check_stream_available("https://bad")
        assert result is False
