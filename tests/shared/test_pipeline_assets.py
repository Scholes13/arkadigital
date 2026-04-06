from pathlib import Path


def test_persist_asset_copies_file_to_shared_run_stage(tmp_path, monkeypatch):
    from shared import pipeline_assets

    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    shared_root = tmp_path / "shared"

    monkeypatch.setattr(pipeline_assets.settings, "PIPELINE_SHARED_ROOT", str(shared_root))

    result = pipeline_assets.persist_asset(
        str(source),
        run_id=7,
        stage="generated",
    )

    target = Path(result)
    assert target.exists()
    assert target.read_bytes() == b"video"
    assert target.parent == shared_root / "run_7" / "generated"


def test_persist_asset_returns_existing_target_path(tmp_path, monkeypatch):
    from shared import pipeline_assets

    shared_root = tmp_path / "shared"
    target = shared_root / "run_7" / "generated" / "source.mp4"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"video")

    monkeypatch.setattr(pipeline_assets.settings, "PIPELINE_SHARED_ROOT", str(shared_root))

    result = pipeline_assets.persist_asset(
        str(target),
        run_id=7,
        stage="generated",
    )

    assert result == str(target)
