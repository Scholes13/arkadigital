"""Video Composer — recipe-driven segment stitching for short-form videos.

Builds a recipe (list of segments) to hit a target duration, then
uses the VideoEditor to stitch them together with optional transitions.
Supports mixing AI-generated segments with YouTube clip segments.
"""

from __future__ import annotations

import logging
import os
import tempfile
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from core.engines.editor import VideoEditor, EditResult

logger = logging.getLogger(__name__)


class SegmentType(str, Enum):
    """Type of a video segment."""
    AI_GENERATED = "ai_generated"
    CLIP = "clip"
    INTRO = "intro"
    OUTRO = "outro"
    TRANSITION = "transition"
    B_ROLL = "b_roll"


@dataclass
class Segment:
    """A single segment in a composition recipe."""
    index: int
    duration: float               # seconds
    segment_type: SegmentType = SegmentType.CLIP
    file_path: str | None = None  # set after file is available
    prompt: str = ""              # for AI-generated segments
    source_url: str = ""          # for clip segments
    start_time: float = 0.0      # clip start offset
    model: str = ""               # video gen model used
    reference_image: str | None = None   # I2V: image to drive this segment
    last_frame_path: str | None = None   # extracted last frame (for chaining)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class CompositionRecipe:
    """A full recipe for composing a short-form video."""
    target_duration: float
    segments: list[Segment]
    transition_type: str = "crossfade"
    transition_duration: float = 0.5
    output_resolution: str = "1080x1920"   # 9:16
    output_fps: int = 30

    @property
    def total_duration(self) -> float:
        return sum(s.duration for s in self.segments)

    @property
    def segment_count(self) -> int:
        return len(self.segments)

    @property
    def is_complete(self) -> bool:
        """All segments have file_path assigned."""
        return all(s.file_path is not None for s in self.segments)


class VideoComposer:
    """Recipe-based video composition engine.

    Usage::

        composer = VideoComposer()
        recipe = composer.build_recipe(target_duration=30, segment_duration=5)
        # Fill segments with file paths...
        result = await composer.compose(recipe)
    """

    def __init__(
        self,
        output_dir: str | None = None,
        editor: VideoEditor | None = None,
    ) -> None:
        self.output_dir = output_dir or tempfile.mkdtemp(prefix="arka_compose_")
        self._editor = editor or VideoEditor(output_dir=self.output_dir)
        os.makedirs(self.output_dir, exist_ok=True)

    # -- recipe building -----------------------------------------------------

    def build_recipe(
        self,
        target_duration: float,
        segment_duration: float = 5.0,
        *,
        transition_type: str = "crossfade",
        transition_duration: float = 0.5,
    ) -> CompositionRecipe:
        """Build a uniform recipe with equal-length segments.

        Parameters
        ----------
        target_duration : float
            Total video length in seconds.
        segment_duration : float
            Length of each segment in seconds.
        transition_type : str
        transition_duration : float

        Returns
        -------
        CompositionRecipe
        """
        if target_duration <= 0:
            raise ValueError("target_duration must be positive")
        if segment_duration <= 0:
            raise ValueError("segment_duration must be positive")

        num_segments = max(1, round(target_duration / segment_duration))
        # Adjust segment duration to exactly match target
        actual_seg_dur = round(target_duration / num_segments, 2)

        segments = [
            Segment(index=i, duration=actual_seg_dur)
            for i in range(num_segments)
        ]

        return CompositionRecipe(
            target_duration=target_duration,
            segments=segments,
            transition_type=transition_type,
            transition_duration=transition_duration,
        )

    def build_mixed_recipe(
        self,
        target_duration: float,
        ai_count: int,
        clip_count: int,
        *,
        ai_duration: float = 5.0,
        clip_duration: float = 5.0,
        pattern: str = "alternate",
    ) -> CompositionRecipe:
        """Build a recipe mixing AI-generated and clip segments.

        Parameters
        ----------
        target_duration : float
        ai_count : int
            Number of AI-generated segments.
        clip_count : int
            Number of YouTube clip segments.
        ai_duration : float
            Duration per AI segment.
        clip_duration : float
            Duration per clip segment.
        pattern : str
            "alternate" — interleave AI and clip.
            "ai_first" — all AI then all clips.
            "clips_first" — all clips then all AI.

        Returns
        -------
        CompositionRecipe
        """
        ai_segments = [
            Segment(
                index=0,  # will be re-indexed
                duration=ai_duration,
                segment_type=SegmentType.AI_GENERATED,
            )
            for _ in range(ai_count)
        ]
        clip_segments = [
            Segment(
                index=0,
                duration=clip_duration,
                segment_type=SegmentType.CLIP,
            )
            for _ in range(clip_count)
        ]

        if pattern == "alternate":
            merged = self._interleave(ai_segments, clip_segments)
        elif pattern == "ai_first":
            merged = ai_segments + clip_segments
        elif pattern == "clips_first":
            merged = clip_segments + ai_segments
        else:
            merged = ai_segments + clip_segments

        # Re-index
        for i, seg in enumerate(merged):
            seg.index = i

        return CompositionRecipe(
            target_duration=target_duration,
            segments=merged,
        )

    def add_intro_outro(
        self,
        recipe: CompositionRecipe,
        *,
        intro_path: str | None = None,
        intro_duration: float = 3.0,
        outro_path: str | None = None,
        outro_duration: float = 3.0,
    ) -> CompositionRecipe:
        """Add intro and/or outro segments to an existing recipe.

        Returns a new recipe with updated segments.
        """
        new_segments = list(recipe.segments)

        if intro_path:
            intro = Segment(
                index=0,
                duration=intro_duration,
                segment_type=SegmentType.INTRO,
                file_path=intro_path,
            )
            new_segments.insert(0, intro)

        if outro_path:
            outro = Segment(
                index=0,
                duration=outro_duration,
                segment_type=SegmentType.OUTRO,
                file_path=outro_path,
            )
            new_segments.append(outro)

        # Re-index
        for i, seg in enumerate(new_segments):
            seg.index = i

        return CompositionRecipe(
            target_duration=recipe.target_duration + (intro_duration if intro_path else 0) + (outro_duration if outro_path else 0),
            segments=new_segments,
            transition_type=recipe.transition_type,
            transition_duration=recipe.transition_duration,
            output_resolution=recipe.output_resolution,
            output_fps=recipe.output_fps,
        )

    # -- composition ---------------------------------------------------------

    async def compose(
        self,
        recipe: CompositionRecipe,
        output_path: str | None = None,
        *,
        with_transitions: bool = True,
    ) -> EditResult:
        """Compose the final video from a completed recipe.

        Parameters
        ----------
        recipe : CompositionRecipe
            Must have all ``file_path`` filled.
        output_path : str, optional
        with_transitions : bool
            Whether to add transitions between segments.

        Returns
        -------
        EditResult
        """
        if not recipe.is_complete:
            missing = [s.index for s in recipe.segments if s.file_path is None]
            raise ValueError(
                f"Recipe not complete. Segments missing file_path: {missing}"
            )

        file_paths = [s.file_path for s in recipe.segments]
        out = output_path or str(
            Path(self.output_dir) / "composed_output.mp4"
        )

        if len(file_paths) == 1:
            # Single segment — just copy
            import shutil
            shutil.copy2(file_paths[0], out)
            return EditResult(
                output_path=out,
                duration=recipe.total_duration,
                filesize_bytes=os.path.getsize(out) if os.path.exists(out) else 0,
                filters_applied=["copy"],
            )

        if with_transitions and len(file_paths) >= 2:
            result = await self._editor.add_transition(
                file_paths,
                output_path=out,
                transition_type=recipe.transition_type,
                transition_duration=recipe.transition_duration,
            )
        else:
            result = await self._editor.concat(
                file_paths,
                output_path=out,
            )

        result.duration = recipe.total_duration
        return result

    # -- utilities -----------------------------------------------------------

    @staticmethod
    def _interleave(a: list, b: list) -> list:
        """Interleave two lists: a0, b0, a1, b1, ..."""
        result = []
        ia, ib = 0, 0
        while ia < len(a) or ib < len(b):
            if ia < len(a):
                result.append(a[ia])
                ia += 1
            if ib < len(b):
                result.append(b[ib])
                ib += 1
        return result

    def get_recipe_summary(self, recipe: CompositionRecipe) -> str:
        """Return a human-readable summary of a recipe."""
        lines = [
            f"Composition Recipe ({recipe.target_duration}s target)",
            f"  Segments: {recipe.segment_count}",
            f"  Total duration: {recipe.total_duration}s",
            f"  Transition: {recipe.transition_type} ({recipe.transition_duration}s)",
            f"  Complete: {recipe.is_complete}",
            "",
        ]
        for seg in recipe.segments:
            status = "✓" if seg.file_path else "○"
            lines.append(
                f"  [{status}] #{seg.index} {seg.segment_type.value} "
                f"{seg.duration}s"
            )
        return "\n".join(lines)
