"""Clip Engine — download, extract info, and segment YouTube videos via yt-dlp.

Provides a pure-Python interface (no CLI shelling) for:
  - Extracting video metadata without downloading
  - Downloading full videos or time-range segments
  - Extracting audio tracks (for Whisper transcription)
  - Listing available formats/qualities
"""

from __future__ import annotations

import asyncio
import logging
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class VideoInfo:
    """Metadata extracted from a video URL."""
    video_id: str
    title: str
    duration: int              # seconds
    channel: str
    channel_id: str
    view_count: int
    upload_date: str           # YYYYMMDD
    thumbnail_url: str
    description: str
    is_live: bool
    formats: list[dict[str, Any]] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class DownloadResult:
    """Result of a video/audio download."""
    file_path: str
    format_id: str
    filesize_bytes: int
    duration: int
    video_id: str


# ---------------------------------------------------------------------------
# ClipEngine
# ---------------------------------------------------------------------------

class ClipEngine:
    """High-level interface to yt-dlp for video downloading and info extraction.

    Usage::

        engine = ClipEngine(output_dir="/tmp/arka/clips")
        info = await engine.get_video_info("https://youtu.be/abc123")
        result = await engine.download_video(info.video_id)
        segment = await engine.download_segment(info.video_id, start=30, end=60)
    """

    # Default yt-dlp options shared across operations
    _BASE_OPTS: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": False,
        "geo_bypass": True,
    }

    def __init__(
        self,
        output_dir: str | None = None,
        cookies_file: str | None = None,
        proxy: str | None = None,
        max_resolution: str = "1080",
    ) -> None:
        self.output_dir = output_dir or tempfile.mkdtemp(prefix="arka_clips_")
        self.cookies_file = cookies_file
        self.proxy = proxy
        self.max_resolution = max_resolution
        os.makedirs(self.output_dir, exist_ok=True)

    # -- public API ----------------------------------------------------------

    async def get_video_info(self, url: str) -> VideoInfo:
        """Extract video metadata without downloading.

        Parameters
        ----------
        url : str
            Any yt-dlp compatible URL (YouTube, Twitch, etc.).

        Returns
        -------
        VideoInfo
        """
        opts = {
            **self._BASE_OPTS,
            "skip_download": True,
        }
        self._apply_extras(opts)

        info = await self._run_extract(url, opts)
        return self._parse_video_info(info)

    async def download_video(
        self,
        url: str,
        *,
        format_spec: str | None = None,
        filename: str | None = None,
    ) -> DownloadResult:
        """Download a full video.

        Parameters
        ----------
        url : str
        format_spec : str, optional
            yt-dlp format selector (e.g. ``"bestvideo[height<=1080]+bestaudio"``).
            Defaults to best quality up to ``self.max_resolution``.
        filename : str, optional
            Output filename (without extension). Auto-generated if omitted.

        Returns
        -------
        DownloadResult
        """
        fmt = format_spec or self._default_format_spec()
        outtmpl = self._outtmpl(filename)

        opts: dict[str, Any] = {
            **self._BASE_OPTS,
            "format": fmt,
            "outtmpl": outtmpl,
            "merge_output_format": "mp4",
        }
        self._apply_extras(opts)

        info = await self._run_download(url, opts)
        return self._parse_download_result(info, outtmpl)

    async def download_segment(
        self,
        url: str,
        start: int,
        end: int,
        *,
        filename: str | None = None,
    ) -> DownloadResult:
        """Download a specific time segment of a video.

        Uses yt-dlp's ``--download-sections`` to fetch only the required range
        (ffmpeg-based re-muxing).

        Parameters
        ----------
        url : str
        start : int
            Start time in seconds.
        end : int
            End time in seconds.
        filename : str, optional

        Returns
        -------
        DownloadResult
        """
        if end <= start:
            raise ValueError(f"end ({end}) must be > start ({start})")

        outtmpl = self._outtmpl(filename)
        section = f"*{start}-{end}"

        opts: dict[str, Any] = {
            **self._BASE_OPTS,
            "format": self._default_format_spec(),
            "outtmpl": outtmpl,
            "merge_output_format": "mp4",
            "download_ranges": _make_download_ranges(section),
            "force_keyframes_at_cuts": True,
        }
        self._apply_extras(opts)

        info = await self._run_download(url, opts)
        result = self._parse_download_result(info, outtmpl)
        result.duration = end - start
        return result

    async def extract_audio(
        self,
        url: str,
        *,
        filename: str | None = None,
        audio_format: str = "mp3",
    ) -> DownloadResult:
        """Download only the audio track (for Whisper transcription).

        Parameters
        ----------
        url : str
        filename : str, optional
        audio_format : str
            Target audio format (mp3, wav, m4a). Default ``"mp3"``.

        Returns
        -------
        DownloadResult
        """
        outtmpl = self._outtmpl(filename, ext=audio_format)

        opts: dict[str, Any] = {
            **self._BASE_OPTS,
            "format": "bestaudio/best",
            "outtmpl": outtmpl,
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": audio_format,
                    "preferredquality": "192",
                }
            ],
        }
        self._apply_extras(opts)

        info = await self._run_download(url, opts)
        return self._parse_download_result(info, outtmpl)

    async def list_formats(self, url: str) -> list[dict[str, Any]]:
        """List available download formats for a URL."""
        info = await self.get_video_info(url)
        return info.formats

    # -- internal helpers ----------------------------------------------------

    def _default_format_spec(self) -> str:
        h = self.max_resolution
        return f"bestvideo[height<={h}]+bestaudio/best[height<={h}]/best"

    def _outtmpl(self, filename: str | None = None, ext: str = "mp4") -> str:
        if filename:
            return str(Path(self.output_dir) / f"{filename}.%(ext)s")
        return str(Path(self.output_dir) / f"%(id)s_%(epoch>%Y%m%d%H%M%S)s.%(ext)s")

    def _apply_extras(self, opts: dict[str, Any]) -> None:
        """Apply cookies/proxy if configured."""
        if self.cookies_file:
            opts["cookiefile"] = self.cookies_file
        if self.proxy:
            opts["proxy"] = self.proxy

    @staticmethod
    def _parse_video_info(info: dict[str, Any]) -> VideoInfo:
        formats_raw = info.get("formats") or []
        formats = [
            {
                "format_id": f.get("format_id", ""),
                "ext": f.get("ext", ""),
                "height": f.get("height"),
                "width": f.get("width"),
                "fps": f.get("fps"),
                "vcodec": f.get("vcodec", ""),
                "acodec": f.get("acodec", ""),
                "filesize": f.get("filesize") or f.get("filesize_approx"),
            }
            for f in formats_raw
        ]

        return VideoInfo(
            video_id=info.get("id", ""),
            title=info.get("title", ""),
            duration=int(info.get("duration") or 0),
            channel=info.get("channel", info.get("uploader", "")),
            channel_id=info.get("channel_id", info.get("uploader_id", "")),
            view_count=int(info.get("view_count") or 0),
            upload_date=info.get("upload_date", ""),
            thumbnail_url=info.get("thumbnail", ""),
            description=info.get("description", ""),
            is_live=bool(info.get("is_live")),
            formats=formats,
            raw=info,
        )

    @staticmethod
    def _parse_download_result(info: dict[str, Any], outtmpl: str) -> DownloadResult:
        # yt-dlp stores the actual filename in `requested_downloads`
        downloads = info.get("requested_downloads") or []
        if downloads:
            file_path = downloads[0].get("filepath", "")
            format_id = downloads[0].get("format_id", "")
            filesize = downloads[0].get("filesize") or downloads[0].get("filesize_approx") or 0
        else:
            # Fallback: construct from template
            video_id = info.get("id", "unknown")
            file_path = outtmpl.replace("%(id)s", video_id).replace("%(ext)s", "mp4")
            format_id = info.get("format_id", "")
            filesize = info.get("filesize") or 0

        return DownloadResult(
            file_path=file_path,
            format_id=format_id,
            filesize_bytes=int(filesize),
            duration=int(info.get("duration") or 0),
            video_id=info.get("id", ""),
        )

    # -- async wrappers around yt-dlp (CPU-bound → thread pool) --------------

    @staticmethod
    async def _run_extract(url: str, opts: dict[str, Any]) -> dict[str, Any]:
        """Run yt-dlp extract_info in a thread pool."""
        import yt_dlp

        def _extract() -> dict[str, Any]:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
                return ydl.sanitize_info(info)  # type: ignore[return-value]

        return await asyncio.to_thread(_extract)

    @staticmethod
    async def _run_download(url: str, opts: dict[str, Any]) -> dict[str, Any]:
        """Run yt-dlp download in a thread pool."""
        import yt_dlp

        def _download() -> dict[str, Any]:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                return ydl.sanitize_info(info)  # type: ignore[return-value]

        return await asyncio.to_thread(_download)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_download_ranges(section: str):
    """Create a download_ranges callback for yt-dlp.

    ``section`` is in the form ``"*START-END"`` (seconds).
    """
    import yt_dlp

    return yt_dlp.utils.download_range_func(
        chapters=None,
        ranges=[section],
    )
