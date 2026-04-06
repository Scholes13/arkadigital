"""Tests for VideoEditor (ffmpeg wrapper).

All ffmpeg/ffprobe calls are mocked. Tests focus on filter construction,
command building, and result parsing.
"""

import os
import pytest
from unittest.mock import AsyncMock, patch

from core.engines.editor import VideoEditor, EditResult


# ---------------------------------------------------------------------------
# EditResult
# ---------------------------------------------------------------------------

class TestEditResult:
    def test_fields(self):
        r = EditResult(
            output_path="/tmp/out.mp4",
            duration=30.0,
            filesize_bytes=1_000_000,
            filters_applied=["crop(9:16, center)"],
        )
        assert r.output_path == "/tmp/out.mp4"
        assert r.filters_applied == ["crop(9:16, center)"]


# ---------------------------------------------------------------------------
# Init
# ---------------------------------------------------------------------------

class TestVideoEditorInit:
    def test_default_output_dir(self):
        editor = VideoEditor()
        assert os.path.exists(editor.output_dir)

    def test_custom_output_dir(self, tmp_path):
        editor = VideoEditor(output_dir=str(tmp_path / "edits"))
        assert os.path.exists(editor.output_dir)

    def test_resolve_binary_prefers_path_lookup(self, tmp_path):
        with patch("core.engines.editor.shutil.which", return_value="/usr/bin/ffmpeg"):
            resolved = VideoEditor._resolve_binary("ffmpeg")

        assert resolved == "/usr/bin/ffmpeg"

    def test_resolve_binary_falls_back_to_winget_links_on_windows(self, monkeypatch):
        monkeypatch.setenv("LOCALAPPDATA", r"C:\Users\Administrator\AppData\Local")

        def _fake_exists(path: str) -> bool:
            normalized = path.replace("/", "\\")
            return normalized == (
                r"C:\Users\Administrator\AppData\Local\Microsoft\WinGet\Links\ffprobe.exe"
            )

        with patch("core.engines.editor.shutil.which", return_value=None), patch(
            "core.engines.editor.os.path.exists",
            side_effect=_fake_exists,
        ):
            resolved = VideoEditor._resolve_binary("ffprobe")

        assert resolved == r"C:\Users\Administrator\AppData\Local\Microsoft\WinGet\Links\ffprobe.exe"

    def test_resolve_binary_uses_latest_winget_package_match(self, monkeypatch):
        monkeypatch.setenv("LOCALAPPDATA", r"C:\Users\Administrator\AppData\Local")
        matches = [
            r"C:\Users\Administrator\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg.Essentials_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-8.0-essentials_build\bin\ffmpeg.exe",
            r"C:\Users\Administrator\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg.Essentials_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-8.2-essentials_build\bin\ffmpeg.exe",
        ]

        with patch("core.engines.editor.shutil.which", return_value=None), patch(
            "core.engines.editor.glob.glob",
            return_value=matches,
        ), patch(
            "core.engines.editor.os.path.exists",
            side_effect=lambda path: path in matches,
        ):
            resolved = VideoEditor._resolve_binary("ffmpeg")

        assert resolved.endswith(r"ffmpeg-8.2-essentials_build\bin\ffmpeg.exe")


# ---------------------------------------------------------------------------
# Crop filter builder
# ---------------------------------------------------------------------------

class TestBuildCropFilter:
    def test_landscape_to_vertical_center(self):
        # 1920x1080 → 9:16 = crop width to 607
        f = VideoEditor._build_crop_filter(1920, 1080, "9:16", "center")
        assert "crop=" in f
        parts = f.replace("crop=", "").split(":")
        new_w, new_h = int(parts[0]), int(parts[1])
        assert new_h == 1080
        assert new_w == int(1080 * 9 / 16)  # 607
        # Center crop: x offset = (1920 - 607) // 2 = 656
        assert int(parts[2]) == (1920 - new_w) // 2

    def test_landscape_to_vertical_left(self):
        f = VideoEditor._build_crop_filter(1920, 1080, "9:16", "left")
        parts = f.replace("crop=", "").split(":")
        assert int(parts[2]) == 0  # x=0 for left

    def test_landscape_to_vertical_right(self):
        f = VideoEditor._build_crop_filter(1920, 1080, "9:16", "right")
        parts = f.replace("crop=", "").split(":")
        new_w = int(parts[0])
        assert int(parts[2]) == 1920 - new_w  # x = width - new_w

    def test_square_to_vertical(self):
        # 1080x1080 → 9:16: source ratio 1.0 > target 0.5625 → crop width
        f = VideoEditor._build_crop_filter(1080, 1080, "9:16", "center")
        parts = f.replace("crop=", "").split(":")
        new_w, new_h = int(parts[0]), int(parts[1])
        assert new_h == 1080
        assert new_w == int(1080 * 9 / 16)  # 607

    def test_3_4_aspect(self):
        f = VideoEditor._build_crop_filter(1920, 1080, "3:4", "center")
        parts = f.replace("crop=", "").split(":")
        new_w, new_h = int(parts[0]), int(parts[1])
        ratio = new_w / new_h
        assert abs(ratio - 3 / 4) < 0.01


# ---------------------------------------------------------------------------
# Watermark position
# ---------------------------------------------------------------------------

class TestWatermarkPosition:
    def test_positions(self):
        assert VideoEditor._watermark_position("top_left") == "10:10"
        assert "W-w" in VideoEditor._watermark_position("top_right")
        assert "H-h" in VideoEditor._watermark_position("bottom_left")
        assert "W-w" in VideoEditor._watermark_position("bottom_right")
        assert "W-w" in VideoEditor._watermark_position("center")

    def test_unknown_defaults_bottom_right(self):
        assert VideoEditor._watermark_position("unknown") == "W-w-10:H-h-10"


# ---------------------------------------------------------------------------
# Auto output path
# ---------------------------------------------------------------------------

class TestAutoOutput:
    def test_generates_path(self, tmp_path):
        editor = VideoEditor(output_dir=str(tmp_path))
        out = editor._auto_output("/videos/input.mp4", "crop")
        assert "input_crop.mp4" in out
        assert str(tmp_path) in out


# ---------------------------------------------------------------------------
# Trim validation
# ---------------------------------------------------------------------------

class TestTrim:
    @pytest.mark.asyncio
    async def test_trim_requires_duration_or_end(self, tmp_path):
        editor = VideoEditor(output_dir=str(tmp_path))
        with pytest.raises(ValueError, match="Either duration or end"):
            await editor.trim("/fake/input.mp4")

    @pytest.mark.asyncio
    async def test_trim_builds_correct_command(self, tmp_path):
        editor = VideoEditor(output_dir=str(tmp_path))
        captured_cmd = []

        async def mock_ffmpeg(cmd):
            captured_cmd.extend(cmd)
            # Create fake output file
            out_path = cmd[-1]
            os.makedirs(os.path.dirname(out_path), exist_ok=True)
            with open(out_path, "wb") as f:
                f.write(b"\x00" * 100)

        with patch.object(editor, "_run_ffmpeg", side_effect=mock_ffmpeg):
            result = await editor.trim(
                "/fake/input.mp4", start=10, duration=30
            )

        assert "-ss" in captured_cmd
        assert "10" in captured_cmd
        assert "-t" in captured_cmd
        assert "30" in captured_cmd
        assert isinstance(result, EditResult)
        assert "trim" in result.filters_applied[0]

    @pytest.mark.asyncio
    async def test_trim_with_end(self, tmp_path):
        editor = VideoEditor(output_dir=str(tmp_path))
        captured_cmd = []

        async def mock_ffmpeg(cmd):
            captured_cmd.extend(cmd)
            out_path = cmd[-1]
            os.makedirs(os.path.dirname(out_path), exist_ok=True)
            with open(out_path, "wb") as f:
                f.write(b"\x00" * 100)

        with patch.object(editor, "_run_ffmpeg", side_effect=mock_ffmpeg):
            await editor.trim("/fake/input.mp4", start=10, end=40)

        assert "-t" in captured_cmd
        idx = captured_cmd.index("-t")
        assert captured_cmd[idx + 1] == "30"  # end - start = 40 - 10


# ---------------------------------------------------------------------------
# Concat
# ---------------------------------------------------------------------------

class TestConcat:
    @pytest.mark.asyncio
    async def test_concat_no_inputs_raises(self, tmp_path):
        editor = VideoEditor(output_dir=str(tmp_path))
        with pytest.raises(ValueError, match="No inputs"):
            await editor.concat([])

    @pytest.mark.asyncio
    async def test_concat_writes_list_file(self, tmp_path):
        editor = VideoEditor(output_dir=str(tmp_path))

        async def mock_ffmpeg(cmd):
            out_path = cmd[-1]
            with open(out_path, "wb") as f:
                f.write(b"\x00")

        with patch.object(editor, "_run_ffmpeg", side_effect=mock_ffmpeg):
            await editor.concat(["/tmp/a.mp4", "/tmp/b.mp4"])

        list_path = os.path.join(str(tmp_path), "_concat_list.txt")
        assert os.path.exists(list_path)
        content = open(list_path).read()
        assert "a.mp4" in content
        assert "b.mp4" in content


# ---------------------------------------------------------------------------
# Transition validation
# ---------------------------------------------------------------------------

class TestTransition:
    @pytest.mark.asyncio
    async def test_transition_requires_two_inputs(self, tmp_path):
        editor = VideoEditor(output_dir=str(tmp_path))
        with pytest.raises(ValueError, match="at least 2"):
            await editor.add_transition(["/tmp/a.mp4"])


# ---------------------------------------------------------------------------
# Crop / subtitle / watermark (mocked ffmpeg)
# ---------------------------------------------------------------------------

class TestCropVertical:
    @pytest.mark.asyncio
    async def test_crop_vertical(self, tmp_path):
        editor = VideoEditor(output_dir=str(tmp_path))

        async def mock_ffmpeg(cmd):
            out_path = cmd[-1]
            with open(out_path, "wb") as f:
                f.write(b"\x00" * 200)

        with patch.object(editor, "probe", new_callable=AsyncMock, return_value={"width": 1920, "height": 1080}):
            with patch.object(editor, "_run_ffmpeg", side_effect=mock_ffmpeg):
                result = await editor.crop_vertical("/tmp/in.mp4")

        assert isinstance(result, EditResult)
        assert "crop" in result.filters_applied[0]

    @pytest.mark.asyncio
    async def test_crop_command_contains_filter(self, tmp_path):
        editor = VideoEditor(output_dir=str(tmp_path))
        captured_cmd = []

        async def mock_ffmpeg(cmd):
            captured_cmd.extend(cmd)
            out_path = cmd[-1]
            with open(out_path, "wb") as f:
                f.write(b"\x00")

        with patch.object(editor, "probe", new_callable=AsyncMock, return_value={"width": 1920, "height": 1080}):
            with patch.object(editor, "_run_ffmpeg", side_effect=mock_ffmpeg):
                await editor.crop_vertical("/tmp/in.mp4", aspect="9:16")

        assert "-vf" in captured_cmd
        vf_idx = captured_cmd.index("-vf")
        assert "crop=" in captured_cmd[vf_idx + 1]


class TestNormalizeVertical:
    @pytest.mark.asyncio
    async def test_normalize_vertical_builds_crop_scale_command(self, tmp_path):
        editor = VideoEditor(output_dir=str(tmp_path))
        captured_cmd = []

        async def mock_ffmpeg(cmd):
            captured_cmd.extend(cmd)
            out_path = cmd[-1]
            with open(out_path, "wb") as f:
                f.write(b"\x00")

        with patch.object(
            editor,
            "probe",
            new_callable=AsyncMock,
            return_value={"width": 1280, "height": 720},
        ):
            with patch.object(editor, "_run_ffmpeg", side_effect=mock_ffmpeg):
                result = await editor.normalize_vertical("/tmp/in.mp4")

        assert isinstance(result, EditResult)
        assert "normalize_vertical" in result.filters_applied[0]
        assert "-vf" in captured_cmd
        vf_idx = captured_cmd.index("-vf")
        assert "crop=" in captured_cmd[vf_idx + 1]
        assert "scale=720:1280" in captured_cmd[vf_idx + 1]
        assert "fps=30" in captured_cmd[vf_idx + 1]


class TestAddSubtitles:
    @pytest.mark.asyncio
    async def test_subtitles_command(self, tmp_path):
        editor = VideoEditor(output_dir=str(tmp_path))
        captured_cmd = []

        async def mock_ffmpeg(cmd):
            captured_cmd.extend(cmd)
            out_path = cmd[-1]
            with open(out_path, "wb") as f:
                f.write(b"\x00")

        with patch.object(editor, "_run_ffmpeg", side_effect=mock_ffmpeg):
            result = await editor.add_subtitles("/tmp/in.mp4", "/tmp/subs.srt")

        assert "subtitles" in result.filters_applied[0]
        assert "-vf" in captured_cmd


class TestAddWatermark:
    @pytest.mark.asyncio
    async def test_watermark_command(self, tmp_path):
        editor = VideoEditor(output_dir=str(tmp_path))
        captured_cmd = []

        async def mock_ffmpeg(cmd):
            captured_cmd.extend(cmd)
            out_path = cmd[-1]
            with open(out_path, "wb") as f:
                f.write(b"\x00")

        with patch.object(editor, "_run_ffmpeg", side_effect=mock_ffmpeg):
            result = await editor.add_watermark("/tmp/in.mp4", "/tmp/wm.png")

        assert "watermark" in result.filters_applied[0]
        assert "-filter_complex" in captured_cmd


class TestAddAudioTrack:
    @pytest.mark.asyncio
    async def test_audio_mix_command(self, tmp_path):
        editor = VideoEditor(output_dir=str(tmp_path))
        captured_cmd = []

        async def mock_ffmpeg(cmd):
            captured_cmd.extend(cmd)
            out_path = cmd[-1]
            with open(out_path, "wb") as f:
                f.write(b"\x00")

        with patch.object(editor, "_run_ffmpeg", side_effect=mock_ffmpeg):
            result = await editor.add_audio_track("/tmp/in.mp4", "/tmp/bg.mp3")

        assert "audio_mix" in result.filters_applied[0]
        assert "-filter_complex" in captured_cmd
        assert "-stream_loop" in captured_cmd  # loop by default
