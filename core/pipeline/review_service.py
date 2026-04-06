from __future__ import annotations

import os
from typing import Any

from core.pipeline.contracts import PromptPackage, ReviewReport


class ReviewService:
    def __init__(self, video_probe_fn: Any | None = None) -> None:
        self._video_probe_fn = video_probe_fn or self._probe_video_asset

    async def review_run(
        self,
        *,
        prompt_package: PromptPackage,
        video_asset_uri: str | None,
        transcript_text: str | None,
        revision_count: int,
        max_revisions: int,
    ) -> ReviewReport:
        probe = await self._video_probe_fn(video_asset_uri or "")
        failure_reasons: list[str] = []
        metadata_changes: dict[str, str] = {}
        prompt_changes: list[str] = []
        quality_score = 0.95

        if not probe.get("readable"):
            quality_score -= 0.6
            failure_reasons.append("video asset unreadable or missing")
            prompt_changes.append("Regenerate with a valid renderable source asset.")

        if probe.get("width", 0) < 720 or probe.get("height", 0) < 1280:
            quality_score -= 0.15
            failure_reasons.append("video resolution is below vertical short baseline")

        if probe.get("frame_count", 0) < 24:
            quality_score -= 0.15
            failure_reasons.append("video is too short or has too few frames")

        transcript = (transcript_text or "").strip()
        if transcript and len(transcript) < 20:
            quality_score -= 0.15
            failure_reasons.append("transcript coverage is too weak for readable captions")

        if not prompt_package.youtube_tags:
            metadata_changes["youtube_tags"] = "Add at least 2 relevant discovery tags."
            quality_score -= 0.1

        if len(prompt_package.youtube_description.strip()) < 30:
            metadata_changes["youtube_description"] = "Expand the description with context and keywords."
            quality_score -= 0.05

        quality_score = max(0.0, min(1.0, quality_score))

        if failure_reasons:
            recommendation = "regenerate_video"
            if revision_count >= max_revisions:
                recommendation = "fail_terminal"
                failure_reasons.append("revision budget exhausted")
        elif metadata_changes:
            recommendation = "revise_metadata"
        else:
            recommendation = "approve_for_upload"

        return ReviewReport(
            quality_score=quality_score,
            recommendation=recommendation,
            failure_reasons=failure_reasons,
            prompt_changes=prompt_changes,
            metadata_changes=metadata_changes,
        )

    @staticmethod
    async def _probe_video_asset(video_asset_uri: str) -> dict[str, Any]:
        if not video_asset_uri or not os.path.exists(video_asset_uri):
            return {
                "readable": False,
                "frame_count": 0,
                "width": 0,
                "height": 0,
                "face_count": 0,
            }

        import cv2

        capture = cv2.VideoCapture(video_asset_uri)
        if not capture.isOpened():
            capture.release()
            return {
                "readable": False,
                "frame_count": 0,
                "width": 0,
                "height": 0,
                "face_count": 0,
            }

        frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        ok, frame = capture.read()
        capture.release()

        face_count = 0
        if ok and frame is not None:
            try:
                classifier = cv2.CascadeClassifier(
                    cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
                )
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                faces = classifier.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4)
                face_count = len(faces)
            except Exception:
                face_count = 0

        return {
            "readable": True,
            "frame_count": frame_count,
            "width": width,
            "height": height,
            "face_count": face_count,
        }
