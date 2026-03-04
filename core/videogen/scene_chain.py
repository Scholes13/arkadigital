"""Scene-chain pipeline — character-consistent multi-segment video generation.

Problem:
  Generating a 15s video as 3×5s text-to-video segments produces
  **inconsistent characters** between scenes.  Each segment gets its
  own random character design.

Solution:
  Use the **last frame** of each segment as the **reference image**
  for the next segment via image-to-video (I2V):

    Segment 1: T2V  (freely generates the first scene)
    Segment 2: I2V  (last frame of seg 1 → keeps character/style)
    Segment 3: I2V  (last frame of seg 2 → continues visual thread)

This module implements that sequential pipeline, coordinating:
  - ``VideoEditor.extract_frame()`` — grabs the last frame
  - ``VideoGenRouter.generate()``   — dispatches T2V / I2V requests
  - ``VideoComposer``               — stitches the final segments

Usage::

    from core.videogen.scene_chain import SceneChainPipeline

    pipeline = SceneChainPipeline(router=router)
    recipe = await pipeline.generate_chained(
        prompts=["Epic sunset intro", "Hero walks toward camera", "Dramatic close-up"],
        segment_duration=5,
    )
    # recipe.is_complete == True — ready for VideoComposer.compose()
"""

from __future__ import annotations

import logging
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.engines.composer import (
    CompositionRecipe,
    Segment,
    SegmentType,
)
from core.engines.editor import VideoEditor
from core.videogen.adapters.base import (
    BudgetMode,
    GenerationMode,
    GenerationRequest,
    GenerationResult,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------

@dataclass
class ChainedSegmentResult:
    """Result of generating a single chained segment."""
    index: int
    generation_result: GenerationResult
    segment: Segment
    reference_image_used: str | None = None  # I2V source image
    last_frame_path: str | None = None       # extracted for next segment


@dataclass
class SceneChainResult:
    """Full result of a scene-chain generation pipeline run."""
    recipe: CompositionRecipe
    segments: list[ChainedSegmentResult]
    total_cost: float = 0.0
    errors: list[str] = field(default_factory=list)

    @property
    def success(self) -> bool:
        return self.recipe.is_complete and not self.errors


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

class SceneChainPipeline:
    """Sequential video generation pipeline with last-frame chaining.

    Each segment after the first uses the last frame of the previous
    segment as a reference image, switching from T2V to I2V mode.
    This preserves character appearance and visual style across scenes.

    Parameters
    ----------
    router : VideoGenRouter | None
        Video generation router.  If ``None``, a default is created.
    editor : VideoEditor | None
        Editor for frame extraction.
    output_dir : str | None
        Working directory for intermediate files (frames, downloads).
    """

    def __init__(
        self,
        router: Any | None = None,
        editor: VideoEditor | None = None,
        output_dir: str | None = None,
    ) -> None:
        self._router = router  # lazy import to avoid circular deps
        self._output_dir = output_dir or tempfile.mkdtemp(prefix="arka_chain_")
        self._editor = editor or VideoEditor(output_dir=self._output_dir)
        os.makedirs(self._output_dir, exist_ok=True)

    @property
    def output_dir(self) -> str:
        return self._output_dir

    # -- public API ----------------------------------------------------------

    async def generate_chained(
        self,
        prompts: list[str],
        *,
        segment_duration: int = 5,
        aspect_ratio: str = "9:16",
        resolution: str = "1080p",
        budget_mode: BudgetMode = BudgetMode.STANDARD,
        style_hint: str | None = None,
        first_segment_image: str | None = None,
        download_fn: Any | None = None,
    ) -> SceneChainResult:
        """Generate a multi-segment video with character consistency.

        Parameters
        ----------
        prompts : list[str]
            One prompt per segment.  Segment count = ``len(prompts)``.
        segment_duration : int
            Duration per segment in seconds (default 5).
        aspect_ratio : str
            Target aspect ratio (default "9:16" for vertical short-form).
        resolution : str
            Target resolution (default "1080p").
        budget_mode : BudgetMode
            Cost tier preference.
        style_hint : str, optional
            Style hint passed to all segments (e.g. "cinematic").
        first_segment_image : str, optional
            If provided, even the first segment uses I2V with this image
            (e.g. a character reference sheet).
        download_fn : callable, optional
            ``async fn(job_id) -> local_path``.  If ``None``, uses
            ``router`` polling + download.

        Returns
        -------
        SceneChainResult
        """
        if not prompts:
            raise ValueError("At least one prompt is required")

        segments: list[ChainedSegmentResult] = []
        recipe_segments: list[Segment] = []
        errors: list[str] = []
        total_cost = 0.0

        last_frame_path: str | None = first_segment_image

        for i, prompt in enumerate(prompts):
            is_first = (i == 0) and (first_segment_image is None)

            # Decide generation mode:
            #   - T2V when it's the first segment (no reference) OR
            #     when we have no last frame (previous failed / extraction failed)
            #   - I2V when we have a reference image to chain from
            if is_first or last_frame_path is None:
                mode = GenerationMode.T2V
                image_url = None
            else:
                mode = GenerationMode.I2V
                image_url = last_frame_path

            logger.info(
                "Scene chain [%d/%d] mode=%s ref_image=%s",
                i + 1, len(prompts), mode.value,
                "yes" if image_url else "no",
            )

            request = GenerationRequest(
                prompt=prompt,
                mode=mode,
                duration=segment_duration,
                resolution=resolution,
                aspect_ratio=aspect_ratio,
                image_url=image_url,
                style_hint=style_hint,
            )

            # --- Generate ---
            try:
                gen_result = await self._generate_segment(
                    request, budget_mode=budget_mode,
                )
            except Exception as exc:
                logger.error("Segment %d generation failed: %s", i, exc)
                errors.append(f"segment_{i}: {exc}")
                # Create placeholder segment so pipeline can continue
                seg = Segment(
                    index=i,
                    duration=segment_duration,
                    segment_type=SegmentType.AI_GENERATED,
                    prompt=prompt,
                )
                recipe_segments.append(seg)
                segments.append(ChainedSegmentResult(
                    index=i,
                    generation_result=GenerationResult(
                        job_id="", status="failed", error=str(exc),
                    ),
                    segment=seg,
                    reference_image_used=image_url,
                ))
                # Can't chain from a failed segment — next one falls back to T2V
                last_frame_path = None
                continue

            total_cost += gen_result.cost

            # --- Download / resolve local path ---
            local_path: str | None = None
            try:
                local_path = await self._resolve_local_path(
                    gen_result, index=i, download_fn=download_fn,
                )
            except Exception as exc:
                logger.error("Segment %d download failed: %s", i, exc)
                errors.append(f"segment_{i}_download: {exc}")

            seg = Segment(
                index=i,
                duration=segment_duration,
                segment_type=SegmentType.AI_GENERATED,
                file_path=local_path,
                prompt=prompt,
                reference_image=image_url,
                model=gen_result.raw.get("model", ""),
            )

            # --- Extract last frame for next segment ---
            extracted_frame: str | None = None
            if local_path and (i < len(prompts) - 1):
                try:
                    extracted_frame = await self._extract_last_frame(
                        local_path, segment_index=i,
                    )
                    seg.last_frame_path = extracted_frame
                except Exception as exc:
                    logger.warning(
                        "Frame extraction failed for segment %d: %s — "
                        "next segment will use T2V",
                        i, exc,
                    )

            last_frame_path = extracted_frame
            recipe_segments.append(seg)

            segments.append(ChainedSegmentResult(
                index=i,
                generation_result=gen_result,
                segment=seg,
                reference_image_used=image_url,
                last_frame_path=extracted_frame,
            ))

        recipe = CompositionRecipe(
            target_duration=segment_duration * len(prompts),
            segments=recipe_segments,
        )

        return SceneChainResult(
            recipe=recipe,
            segments=segments,
            total_cost=total_cost,
            errors=errors,
        )

    def plan_chain(
        self,
        prompts: list[str],
        *,
        segment_duration: int = 5,
        first_segment_image: str | None = None,
    ) -> list[dict[str, Any]]:
        """Preview the generation plan without executing.

        Returns a list of dicts describing each segment's planned mode
        and configuration.  Useful for cost estimation and user preview.
        """
        plan: list[dict[str, Any]] = []
        for i, prompt in enumerate(prompts):
            is_first = (i == 0) and (first_segment_image is None)
            plan.append({
                "index": i,
                "prompt": prompt,
                "mode": GenerationMode.T2V.value if is_first else GenerationMode.I2V.value,
                "duration": segment_duration,
                "uses_reference_image": not is_first or first_segment_image is not None,
                "note": (
                    "First segment — text-to-video" if is_first
                    else f"Uses last frame from segment {i - 1}"
                ),
            })
        return plan

    # -- internal ------------------------------------------------------------

    async def _generate_segment(
        self,
        request: GenerationRequest,
        *,
        budget_mode: BudgetMode = BudgetMode.STANDARD,
    ) -> GenerationResult:
        """Generate a single segment via the router."""
        if self._router is None:
            raise RuntimeError(
                "No VideoGenRouter configured. "
                "Pass router= to SceneChainPipeline()."
            )
        return await self._router.generate(request, budget_mode=budget_mode)

    async def _extract_last_frame(
        self,
        video_path: str,
        *,
        segment_index: int = 0,
    ) -> str:
        """Extract the last frame of a video segment.

        Returns the path to the extracted PNG image.
        """
        output_path = str(
            Path(self._output_dir) / f"seg{segment_index}_lastframe.png"
        )
        return await self._editor.extract_frame(
            video_path, output_path=output_path, last_frame=True,
        )

    async def _resolve_local_path(
        self,
        result: GenerationResult,
        *,
        index: int = 0,
        download_fn: Any | None = None,
    ) -> str:
        """Download the generated video to a local file.

        Uses *download_fn* if provided, otherwise tries
        ``result.video_url`` directly.
        """
        local = str(Path(self._output_dir) / f"seg{index}.mp4")

        if download_fn is not None:
            path = await download_fn(result.job_id)
            return str(path)

        if result.video_url:
            import httpx
            async with httpx.AsyncClient(timeout=300) as client:
                resp = await client.get(result.video_url)
                resp.raise_for_status()
                with open(local, "wb") as f:
                    f.write(resp.content)
            return local

        raise RuntimeError(
            f"No video_url and no download_fn for job {result.job_id}"
        )
