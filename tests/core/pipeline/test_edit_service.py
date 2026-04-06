import pytest
import json
from pathlib import Path


@pytest.mark.asyncio
async def test_edit_service_prepares_publish_asset(monkeypatch, tmp_path):
    from core.pipeline.edit_service import EditService

    video_path = tmp_path / "generated.mp4"
    video_path.write_bytes(b"\x00")

    async def fake_extract_frame(input_path, output_path=None, **kwargs):
        thumb = tmp_path / "thumb.png"
        thumb.write_bytes(b"\x00")
        return str(thumb)

    async def fake_probe(path):
        return {"width": 1080, "height": 1920, "duration": 12.0}

    service = EditService()
    monkeypatch.setattr(service._editor, "extract_frame", fake_extract_frame)
    monkeypatch.setattr(service._editor, "probe", fake_probe)

    result = await service.prepare_publish_asset(str(video_path))

    assert result.output_path == str(video_path)
    assert result.thumbnail_path.endswith("thumb.png")
    assert result.filters_applied == ["prepare_publish_asset"]


@pytest.mark.asyncio
async def test_edit_service_rejects_missing_video():
    from core.pipeline.edit_service import EditService, EditServiceError

    service = EditService()

    with pytest.raises(EditServiceError, match="not found"):
        await service.prepare_publish_asset("I:/tmp/missing.mp4")


@pytest.mark.asyncio
async def test_edit_service_resolves_chain_manifest_and_composes(monkeypatch, tmp_path):
    from core.engines.editor import EditResult
    from core.pipeline.edit_service import EditService

    generated_dir = tmp_path / "run_7" / "generated"
    generated_dir.mkdir(parents=True)
    seg0 = generated_dir / "seg0.mp4"
    seg1 = generated_dir / "seg1.mp4"
    seg0.write_bytes(b"\x00")
    seg1.write_bytes(b"\x00")
    manifest = generated_dir / "chain_manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "segments": [
                    {"file_path": str(seg0), "duration_seconds": 8, "prompt": "seg0"},
                    {"file_path": str(seg1), "duration_seconds": 10, "prompt": "seg1"},
                ]
            }
        ),
        encoding="utf-8",
    )

    service = EditService()

    async def fake_compose(recipe, output_path=None, with_transitions=True):
        final_path = tmp_path / "run_7" / "edited" / "final.mp4"
        final_path.parent.mkdir(parents=True, exist_ok=True)
        final_path.write_bytes(b"\x00")
        return EditResult(
            output_path=str(final_path),
            duration=18.0,
            filesize_bytes=1,
            filters_applied=["concat"],
        )

    async def fake_extract_frame(input_path, output_path=None, **kwargs):
        thumb = tmp_path / "run_7" / "edited" / "thumb.png"
        thumb.write_bytes(b"\x00")
        return str(thumb)

    async def fake_probe(path):
        return {"width": 1080, "height": 1920, "duration": 18.0}

    monkeypatch.setattr("shared.config.settings.PIPELINE_SHARED_ROOT", str(tmp_path))
    monkeypatch.setattr(service._composer, "compose", fake_compose)
    monkeypatch.setattr(service._editor, "extract_frame", fake_extract_frame)
    monkeypatch.setattr(service._editor, "probe", fake_probe)

    result = await service.prepare_publish_asset(str(seg0), run_id=7)

    assert result.output_path.endswith("final.mp4")
    assert result.thumbnail_path.endswith("thumb.png")
    assert "compose" in result.filters_applied


@pytest.mark.asyncio
async def test_edit_service_records_probe_metadata_and_falls_back_when_probe_fails(monkeypatch, tmp_path):
    from core.engines.editor import EditResult
    from core.pipeline.edit_service import EditService

    generated_dir = tmp_path / "run_9" / "generated"
    generated_dir.mkdir(parents=True)
    seg0 = generated_dir / "seg0.mp4"
    seg1 = generated_dir / "seg1.mp4"
    seg0.write_bytes(b"\x00")
    seg1.write_bytes(b"\x00")
    manifest = generated_dir / "chain_manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "segments": [
                    {"file_path": str(seg0), "duration_seconds": 8, "prompt": "seg0"},
                    {"file_path": str(seg1), "duration_seconds": 10, "prompt": "seg1"},
                ]
            }
        ),
        encoding="utf-8",
    )

    service = EditService()

    async def fake_compose(recipe, output_path=None, with_transitions=True):
        final_path = tmp_path / "run_9" / "edited" / "final.mp4"
        final_path.parent.mkdir(parents=True, exist_ok=True)
        final_path.write_bytes(b"\x00")
        return EditResult(
            output_path=str(final_path),
            duration=18.0,
            filesize_bytes=1,
            filters_applied=["concat"],
        )

    async def fake_extract_frame(input_path, output_path=None, **kwargs):
        thumb = tmp_path / "run_9" / "edited" / "thumb.png"
        thumb.write_bytes(b"\x00")
        return str(thumb)

    async def fake_probe_segment(path):
        if path.endswith("seg0.mp4"):
            raise RuntimeError("opencv unavailable")
        return {"path": path, "width": 1080, "height": 1920, "face_count": 0, "readable": True}

    async def fake_probe(path):
        return {"width": 1080, "height": 1920, "duration": 18.0}

    monkeypatch.setattr("shared.config.settings.PIPELINE_SHARED_ROOT", str(tmp_path))
    monkeypatch.setattr(service._composer, "compose", fake_compose)
    monkeypatch.setattr(service._editor, "extract_frame", fake_extract_frame)
    monkeypatch.setattr(service, "_probe_segment", fake_probe_segment)
    monkeypatch.setattr(service._editor, "probe", fake_probe)

    result = await service.prepare_publish_asset(str(seg0), run_id=9)

    assert result.output_path.endswith("final.mp4")
    assert result.probe_metadata["segments"][0]["readable"] is False
    assert "probe_error" in result.probe_metadata["segments"][0]
    assert result.probe_metadata["segments"][1]["readable"] is True


@pytest.mark.asyncio
async def test_edit_service_normalizes_landscape_composition_before_thumbnail(monkeypatch, tmp_path):
    from core.engines.editor import EditResult
    from core.pipeline.edit_service import EditService

    generated_dir = tmp_path / "run_11" / "generated"
    generated_dir.mkdir(parents=True)
    seg0 = generated_dir / "seg0.mp4"
    seg1 = generated_dir / "seg1.mp4"
    seg0.write_bytes(b"\x00")
    seg1.write_bytes(b"\x00")
    manifest = generated_dir / "chain_manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "segments": [
                    {"file_path": str(seg0), "duration_seconds": 8, "prompt": "seg0"},
                    {"file_path": str(seg1), "duration_seconds": 10, "prompt": "seg1"},
                ]
            }
        ),
        encoding="utf-8",
    )

    service = EditService()
    captured = {}

    async def fake_compose(recipe, output_path=None, with_transitions=True):
        final_path = tmp_path / "run_11" / "edited" / "final.mp4"
        final_path.parent.mkdir(parents=True, exist_ok=True)
        final_path.write_bytes(b"\x00")
        return EditResult(
            output_path=str(final_path),
            duration=18.0,
            filesize_bytes=1,
            filters_applied=["concat"],
        )

    async def fake_probe(path):
        return {"width": 1280, "height": 720, "duration": 18.0}

    async def fake_normalize_vertical(input_path, output_path=None, **kwargs):
        captured["input_path"] = input_path
        captured["output_path"] = output_path
        Path(output_path).write_bytes(b"\x00")
        return EditResult(
            output_path=str(output_path),
            duration=18.0,
            filesize_bytes=1,
            filters_applied=["normalize_vertical(720x1280)"],
        )

    async def fake_extract_frame(input_path, output_path=None, **kwargs):
        captured["thumbnail_input_path"] = input_path
        thumb = tmp_path / "run_11" / "edited" / "thumb.png"
        thumb.write_bytes(b"\x00")
        return str(thumb)

    monkeypatch.setattr("shared.config.settings.PIPELINE_SHARED_ROOT", str(tmp_path))
    monkeypatch.setattr(service._composer, "compose", fake_compose)
    monkeypatch.setattr(service._editor, "probe", fake_probe)
    monkeypatch.setattr(service._editor, "normalize_vertical", fake_normalize_vertical)
    monkeypatch.setattr(service._editor, "extract_frame", fake_extract_frame)

    result = await service.prepare_publish_asset(str(seg0), run_id=11)

    assert result.output_path.endswith("final.mp4")
    assert result.thumbnail_path.endswith("thumb.png")
    assert "normalize_vertical" in result.filters_applied
    assert captured["input_path"].endswith("final.mp4")
    assert captured["output_path"].endswith("final.mp4")
    assert captured["thumbnail_input_path"].endswith("final.mp4")
