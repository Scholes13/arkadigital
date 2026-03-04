"""Tests for ClipEngine (yt-dlp wrapper).

All tests mock yt_dlp to avoid network calls and yt-dlp dependency
in CI. Each test verifies the ClipEngine orchestration logic: option
building, result parsing, and async delegation.
"""

import pytest
from unittest.mock import patch, MagicMock, AsyncMock
from pathlib import Path

from core.engines.clip_engine import ClipEngine, VideoInfo, DownloadResult


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

def _fake_info(**overrides) -> dict:
    """Build a realistic yt-dlp info_dict."""
    defaults = {
        "id": "dQw4w9WgXcQ",
        "title": "Test Video Title",
        "duration": 212,
        "channel": "TestChannel",
        "channel_id": "UC123",
        "view_count": 1_000_000,
        "upload_date": "20240101",
        "thumbnail": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hq.jpg",
        "description": "Test description",
        "is_live": False,
        "formats": [
            {
                "format_id": "303",
                "ext": "webm",
                "height": 1080,
                "width": 1920,
                "fps": 60,
                "vcodec": "vp9",
                "acodec": "none",
                "filesize": 50_000_000,
            },
            {
                "format_id": "140",
                "ext": "m4a",
                "height": None,
                "width": None,
                "fps": None,
                "vcodec": "none",
                "acodec": "mp4a.40.2",
                "filesize": 3_000_000,
            },
        ],
        "requested_downloads": [
            {
                "filepath": "/tmp/arka_clips/dQw4w9WgXcQ_20240101120000.mp4",
                "format_id": "303+140",
                "filesize": 53_000_000,
            }
        ],
    }
    defaults.update(overrides)
    return defaults


# ---------------------------------------------------------------------------
# VideoInfo / DownloadResult dataclass tests
# ---------------------------------------------------------------------------

class TestVideoInfo:
    def test_defaults(self):
        vi = VideoInfo(
            video_id="abc", title="T", duration=10, channel="C",
            channel_id="UC1", view_count=0, upload_date="20240101",
            thumbnail_url="", description="", is_live=False,
        )
        assert vi.video_id == "abc"
        assert vi.formats == []
        assert vi.raw == {}

    def test_is_live_flag(self):
        vi = VideoInfo(
            video_id="x", title="", duration=0, channel="",
            channel_id="", view_count=0, upload_date="",
            thumbnail_url="", description="", is_live=True,
        )
        assert vi.is_live is True


class TestDownloadResult:
    def test_fields(self):
        dr = DownloadResult(
            file_path="/tmp/video.mp4",
            format_id="303",
            filesize_bytes=1_000_000,
            duration=60,
            video_id="abc",
        )
        assert dr.file_path == "/tmp/video.mp4"
        assert dr.duration == 60


# ---------------------------------------------------------------------------
# ClipEngine init
# ---------------------------------------------------------------------------

class TestClipEngineInit:
    def test_default_output_dir(self):
        engine = ClipEngine()
        assert Path(engine.output_dir).exists()

    def test_custom_output_dir(self, tmp_path):
        engine = ClipEngine(output_dir=str(tmp_path / "clips"))
        assert engine.output_dir == str(tmp_path / "clips")

    def test_cookies_and_proxy(self):
        engine = ClipEngine(cookies_file="/tmp/cookies.txt", proxy="socks5://x")
        assert engine.cookies_file == "/tmp/cookies.txt"
        assert engine.proxy == "socks5://x"

    def test_default_max_resolution(self):
        engine = ClipEngine()
        assert engine.max_resolution == "1080"


# ---------------------------------------------------------------------------
# Option building
# ---------------------------------------------------------------------------

class TestOptionBuilding:
    def test_default_format_spec(self):
        engine = ClipEngine(max_resolution="720")
        fmt = engine._default_format_spec()
        assert "720" in fmt
        assert "bestvideo" in fmt

    def test_outtmpl_custom_filename(self, tmp_path):
        engine = ClipEngine(output_dir=str(tmp_path))
        tmpl = engine._outtmpl("my_video")
        assert "my_video" in tmpl

    def test_outtmpl_default(self, tmp_path):
        engine = ClipEngine(output_dir=str(tmp_path))
        tmpl = engine._outtmpl()
        assert "%(id)s" in tmpl

    def test_apply_extras_cookies(self):
        engine = ClipEngine(cookies_file="/tmp/c.txt")
        opts: dict = {}
        engine._apply_extras(opts)
        assert opts["cookiefile"] == "/tmp/c.txt"

    def test_apply_extras_proxy(self):
        engine = ClipEngine(proxy="http://proxy:8080")
        opts: dict = {}
        engine._apply_extras(opts)
        assert opts["proxy"] == "http://proxy:8080"

    def test_apply_extras_no_extras(self):
        engine = ClipEngine()
        opts: dict = {}
        engine._apply_extras(opts)
        assert "cookiefile" not in opts
        assert "proxy" not in opts


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

class TestParseVideoInfo:
    def test_parses_all_fields(self):
        info = _fake_info()
        vi = ClipEngine._parse_video_info(info)
        assert vi.video_id == "dQw4w9WgXcQ"
        assert vi.title == "Test Video Title"
        assert vi.duration == 212
        assert vi.channel == "TestChannel"
        assert vi.channel_id == "UC123"
        assert vi.view_count == 1_000_000
        assert vi.upload_date == "20240101"
        assert vi.is_live is False
        assert len(vi.formats) == 2

    def test_parses_formats(self):
        info = _fake_info()
        vi = ClipEngine._parse_video_info(info)
        video_fmt = vi.formats[0]
        assert video_fmt["format_id"] == "303"
        assert video_fmt["height"] == 1080
        assert video_fmt["ext"] == "webm"

    def test_handles_missing_fields(self):
        vi = ClipEngine._parse_video_info({"id": "x"})
        assert vi.video_id == "x"
        assert vi.title == ""
        assert vi.duration == 0
        assert vi.formats == []

    def test_uses_uploader_fallback(self):
        vi = ClipEngine._parse_video_info(
            {"id": "x", "uploader": "Fallback", "uploader_id": "UC_FB"}
        )
        assert vi.channel == "Fallback"
        assert vi.channel_id == "UC_FB"


class TestParseDownloadResult:
    def test_parses_from_requested_downloads(self):
        info = _fake_info()
        dr = ClipEngine._parse_download_result(info, "/tmp/out.mp4")
        assert dr.file_path == "/tmp/arka_clips/dQw4w9WgXcQ_20240101120000.mp4"
        assert dr.format_id == "303+140"
        assert dr.filesize_bytes == 53_000_000
        assert dr.video_id == "dQw4w9WgXcQ"
        assert dr.duration == 212

    def test_fallback_without_requested_downloads(self):
        info = {"id": "abc123", "format_id": "18", "filesize": 999, "duration": 30}
        outtmpl = "/tmp/%(id)s.%(ext)s"
        dr = ClipEngine._parse_download_result(info, outtmpl)
        assert "abc123" in dr.file_path
        assert dr.format_id == "18"
        assert dr.filesize_bytes == 999


# ---------------------------------------------------------------------------
# Async operations (mocked yt-dlp)
# ---------------------------------------------------------------------------

class TestGetVideoInfo:
    @pytest.mark.asyncio
    async def test_get_video_info(self):
        engine = ClipEngine()
        fake = _fake_info()
        with patch.object(engine, "_run_extract", new_callable=AsyncMock, return_value=fake):
            info = await engine.get_video_info("https://youtu.be/dQw4w9WgXcQ")
        assert isinstance(info, VideoInfo)
        assert info.video_id == "dQw4w9WgXcQ"
        assert info.title == "Test Video Title"

    @pytest.mark.asyncio
    async def test_get_video_info_passes_skip_download(self):
        engine = ClipEngine()
        fake = _fake_info()
        captured_opts = {}

        async def _capture_extract(url, opts):
            captured_opts.update(opts)
            return fake

        with patch.object(engine, "_run_extract", side_effect=_capture_extract):
            await engine.get_video_info("https://youtu.be/x")
        assert captured_opts.get("skip_download") is True


class TestDownloadVideo:
    @pytest.mark.asyncio
    async def test_download_video(self, tmp_path):
        engine = ClipEngine(output_dir=str(tmp_path))
        fake = _fake_info()
        with patch.object(engine, "_run_download", new_callable=AsyncMock, return_value=fake):
            result = await engine.download_video("https://youtu.be/dQw4w9WgXcQ")
        assert isinstance(result, DownloadResult)
        assert result.video_id == "dQw4w9WgXcQ"

    @pytest.mark.asyncio
    async def test_download_custom_format(self, tmp_path):
        engine = ClipEngine(output_dir=str(tmp_path))
        fake = _fake_info()
        captured_opts = {}

        async def _capture(url, opts):
            captured_opts.update(opts)
            return fake

        with patch.object(engine, "_run_download", side_effect=_capture):
            await engine.download_video(
                "https://youtu.be/x", format_spec="bestvideo[height<=720]"
            )
        assert captured_opts["format"] == "bestvideo[height<=720]"

    @pytest.mark.asyncio
    async def test_download_custom_filename(self, tmp_path):
        engine = ClipEngine(output_dir=str(tmp_path))
        fake = _fake_info()
        captured_opts = {}

        async def _capture(url, opts):
            captured_opts.update(opts)
            return fake

        with patch.object(engine, "_run_download", side_effect=_capture):
            await engine.download_video("https://youtu.be/x", filename="my_clip")
        assert "my_clip" in captured_opts["outtmpl"]


class TestDownloadSegment:
    @pytest.mark.asyncio
    async def test_download_segment(self, tmp_path):
        engine = ClipEngine(output_dir=str(tmp_path))
        fake = _fake_info()
        with patch.object(engine, "_run_download", new_callable=AsyncMock, return_value=fake):
            result = await engine.download_segment(
                "https://youtu.be/dQw4w9WgXcQ", start=30, end=60,
            )
        assert isinstance(result, DownloadResult)
        assert result.duration == 30  # end - start

    @pytest.mark.asyncio
    async def test_segment_invalid_range(self, tmp_path):
        engine = ClipEngine(output_dir=str(tmp_path))
        with pytest.raises(ValueError, match="end.*must be > start"):
            await engine.download_segment("https://youtu.be/x", start=60, end=30)

    @pytest.mark.asyncio
    async def test_segment_equal_range(self, tmp_path):
        engine = ClipEngine(output_dir=str(tmp_path))
        with pytest.raises(ValueError):
            await engine.download_segment("https://youtu.be/x", start=30, end=30)


class TestExtractAudio:
    @pytest.mark.asyncio
    async def test_extract_audio(self, tmp_path):
        engine = ClipEngine(output_dir=str(tmp_path))
        fake = _fake_info()
        captured_opts = {}

        async def _capture(url, opts):
            captured_opts.update(opts)
            return fake

        with patch.object(engine, "_run_download", side_effect=_capture):
            result = await engine.extract_audio("https://youtu.be/x")
        assert captured_opts["format"] == "bestaudio/best"
        assert captured_opts["postprocessors"][0]["key"] == "FFmpegExtractAudio"
        assert isinstance(result, DownloadResult)

    @pytest.mark.asyncio
    async def test_extract_audio_wav(self, tmp_path):
        engine = ClipEngine(output_dir=str(tmp_path))
        fake = _fake_info()
        captured_opts = {}

        async def _capture(url, opts):
            captured_opts.update(opts)
            return fake

        with patch.object(engine, "_run_download", side_effect=_capture):
            await engine.extract_audio("https://youtu.be/x", audio_format="wav")
        assert captured_opts["postprocessors"][0]["preferredcodec"] == "wav"


class TestListFormats:
    @pytest.mark.asyncio
    async def test_list_formats(self):
        engine = ClipEngine()
        fake = _fake_info()
        with patch.object(engine, "_run_extract", new_callable=AsyncMock, return_value=fake):
            formats = await engine.list_formats("https://youtu.be/x")
        assert len(formats) == 2
        assert formats[0]["format_id"] == "303"
