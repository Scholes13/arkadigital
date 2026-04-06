from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.engines.composer import CompositionRecipe, Segment, SegmentType, VideoComposer
from core.engines.editor import VideoEditor
from shared.config import settings


class EditServiceError(RuntimeError):
    pass


@dataclass
class PreparedAsset:
    output_path: str
    thumbnail_path: str
    filters_applied: list[str]
    probe_metadata: dict[str, Any] = field(default_factory=dict)


class EditService:
    def __init__(
        self,
        editor: VideoEditor | None = None,
        composer: VideoComposer | None = None,
    ) -> None:
        self._editor = editor or VideoEditor()
        self._composer = composer or VideoComposer(editor=self._editor)

    async def prepare_publish_asset(
        self,
        video_asset_uri: str,
        *,
        run_id: int | None = None,
    ) -> PreparedAsset:
        if not video_asset_uri or not os.path.exists(video_asset_uri):
            raise EditServiceError(f"Video asset not found: {video_asset_uri}")

        output_path = video_asset_uri
        filters_applied = ["prepare_publish_asset"]
        probe_metadata: dict[str, Any] = {"segments": []}
        manifest = self._load_chain_manifest(run_id)
        if manifest is not None:
            probe_metadata = await self._collect_probe_metadata(manifest)
            output_path = await self._compose_from_manifest(manifest, run_id=run_id)
            filters_applied.append("compose")
            filters_applied.append("opencv_probe")

        output_path, normalization_filters = await self._ensure_vertical_short(
            output_path,
        )
        filters_applied.extend(normalization_filters)

        thumbnail_path = await self._editor.extract_frame(
            output_path,
            last_frame=False,
        )
        return PreparedAsset(
            output_path=output_path,
            thumbnail_path=thumbnail_path,
            filters_applied=filters_applied,
            probe_metadata=probe_metadata,
        )

    async def _ensure_vertical_short(self, output_path: str) -> tuple[str, list[str]]:
        probe = await self._editor.probe(output_path)
        if probe.get("width", 0) >= 720 and probe.get("height", 0) >= 1280:
            return output_path, []

        result = await self._editor.normalize_vertical(
            output_path,
            output_path=output_path,
            aspect="9:16",
            width=720,
            height=1280,
            fps=30,
        )
        return result.output_path, ["normalize_vertical"]

    async def _compose_from_manifest(self, manifest: dict, *, run_id: int | None) -> str:
        segments = [
            Segment(
                index=index,
                duration=float(item["duration_seconds"]),
                segment_type=SegmentType.AI_GENERATED,
                file_path=item["file_path"],
                prompt=item.get("prompt", ""),
            )
            for index, item in enumerate(manifest.get("segments", []))
        ]
        if not segments:
            raise EditServiceError("Chain manifest does not contain any segments")

        output_path = None
        if run_id is not None:
            output_dir = Path(settings.PIPELINE_SHARED_ROOT) / f"run_{run_id}" / "edited"
            output_dir.mkdir(parents=True, exist_ok=True)
            output_path = str(output_dir / "final.mp4")

        recipe = CompositionRecipe(
            target_duration=sum(segment.duration for segment in segments),
            segments=segments,
        )
        result = await self._composer.compose(recipe, output_path=output_path, with_transitions=False)
        return result.output_path

    def _load_chain_manifest(self, run_id: int | None) -> dict | None:
        if run_id is None:
            return None
        manifest_path = Path(settings.PIPELINE_SHARED_ROOT) / f"run_{run_id}" / "generated" / "chain_manifest.json"
        if not manifest_path.exists():
            return None
        with open(manifest_path, "r", encoding="utf-8") as handle:
            return json.load(handle)

    async def _collect_probe_metadata(self, manifest: dict) -> dict[str, Any]:
        segments = []
        for item in manifest.get("segments", []):
            path = str(item.get("file_path", ""))
            try:
                probe = await self._probe_segment(path)
            except Exception as exc:
                probe = {
                    "path": path,
                    "readable": False,
                    "width": 0,
                    "height": 0,
                    "frame_count": 0,
                    "face_count": 0,
                    "probe_error": str(exc),
                }
            segments.append(probe)
        return {"segments": segments}

    @staticmethod
    async def _probe_segment(path: str) -> dict[str, Any]:
        import cv2

        capture = cv2.VideoCapture(path)
        if not capture.isOpened():
            capture.release()
            return {
                "path": path,
                "readable": False,
                "width": 0,
                "height": 0,
                "frame_count": 0,
                "face_count": 0,
            }

        frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        ok, frame = capture.read()
        capture.release()

        face_count = 0
        if ok and frame is not None:
            classifier = cv2.CascadeClassifier(
                cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
            )
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = classifier.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4)
            face_count = len(faces)

        return {
            "path": path,
            "readable": True,
            "width": width,
            "height": height,
            "frame_count": frame_count,
            "face_count": face_count,
        }
