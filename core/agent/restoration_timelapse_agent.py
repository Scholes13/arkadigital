"""End-to-end restoration timelapse orchestration service."""

from __future__ import annotations

import hashlib
import json
import logging
import random
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.agent.flow_short_runner import FlowShortRunner, ShortSegmentSpec
from core.agent.restoration_timelapse_library import RestorationVocabulary
from core.agent.restoration_timelapse_schema import (
    RestorationAgentRunResult,
    RestorationBeatSheet,
    RestorationCreativePackage,
    RestorationPhase,
    RestorationProductionResult,
    RestorationSegmentResult,
)
from core.publishers.base import Platform, PublishRequest, PublishResult


logger = logging.getLogger(__name__)


class PromptValidationError(ValueError):
    """Raised when a prompt fails quality guardrails."""
    pass


class RestorationTimelapseAgent:
    """Agent for generating restoration timelapse videos."""

    def __init__(
        self,
        *,
        brain: Any | None = None,
        short_runner: FlowShortRunner | None = None,
        publisher: Any | None = None,
        tracker: Any | None = None,
        output_dir: str | Path = "outputs/restoration_timelapse",
        concept_history_path: str | Path | None = None,
    ) -> None:
        self._brain = brain
        self._short_runner = short_runner or FlowShortRunner(output_dir=output_dir)
        self._publisher = publisher
        self._tracker = tracker
        self._output_dir = Path(output_dir)
        self._output_dir.mkdir(parents=True, exist_ok=True)
        self._concept_history_path = Path(
            concept_history_path or (self._output_dir / "concept_history.jsonl")
        )

    async def run(
        self,
        *,
        subniche: str,
        concept: str | None = None,
        dry_run_publish: bool = True,
    ) -> RestorationAgentRunResult:
        """Generate a restoration timelapse video."""
        canonical_subniche = RestorationVocabulary.normalize_subniche(subniche)
        if canonical_subniche not in RestorationVocabulary.CANONICAL_SUBNICHES:
            raise ValueError(
                f"Invalid subniche: {subniche}. Must be one of {RestorationVocabulary.CANONICAL_SUBNICHES}"
            )

        creative_package = await self._build_creative_package(canonical_subniche, concept)
        
        # Validate all prompts
        for phase in creative_package.beat_sheet.phases:
            self._validate_prompt(phase.prompt)
        
        fingerprint = self._compute_fingerprint(creative_package)

        run_dir = self._output_dir / self._timestamped_slug(creative_package.concept)
        run_dir.mkdir(parents=True, exist_ok=True)

        self._write_json(run_dir / "creative_package.json", asdict(creative_package))
        self._write_json(run_dir / "beat_sheet.json", asdict(creative_package.beat_sheet))

        # Convert beat sheet phases to segment specs
        segments = [
            ShortSegmentSpec(
                prompt=phase.prompt,
                duration_seconds=phase.duration_seconds,
                timelapse_speed=phase.timelapse_speed,
            )
            for phase in creative_package.beat_sheet.phases
        ]

        # Run production
        flow_result = await self._short_runner.run(
            title=creative_package.title,
            segments=segments,
            total_duration_seconds=creative_package.beat_sheet.total_duration_seconds,
        )

        # Convert flow result to restoration production result
        production = RestorationProductionResult(
            project_id=flow_result.project_id,
            segments=[
                RestorationSegmentResult(
                    index=seg.index,
                    phase_name=creative_package.beat_sheet.phases[seg.index].phase_name,
                    mode=seg.mode,
                    prompt=seg.prompt,
                    video_path=seg.video_path,
                    last_frame_path=seg.last_frame_path,
                    target_duration_seconds=seg.target_duration_seconds,
                    applied_speed=seg.applied_speed,
                    actual_duration_seconds=seg.actual_duration_seconds,
                )
                for seg in flow_result.segments
            ],
            final_video_path=flow_result.final_video_path,
            total_duration_seconds=sum(
                seg.actual_duration_seconds or 0.0 for seg in flow_result.segments
            ),
        )

        # Validate timing
        self._validate_timing(production, creative_package.beat_sheet)

        self._write_json(
            run_dir / "production.json",
            {
                "project_id": production.project_id,
                "final_video_path": production.final_video_path,
                "total_duration_seconds": production.total_duration_seconds,
                "timing_status": production.timing_status,
                "timing_notes": production.timing_notes,
                "segments": [asdict(seg) for seg in production.segments],
            },
        )

        publish_result: PublishResult | None = None
        if not dry_run_publish and self._publisher is not None:
            publish_result = await self._publisher.publish(
                PublishRequest(
                    video_path=production.final_video_path,
                    platform=Platform.YOUTUBE,
                    title=creative_package.title,
                    caption=creative_package.description,
                    description=creative_package.description,
                    hashtags=[tag.lstrip("#") for tag in creative_package.hashtags],
                    metadata={"privacy": "public", "category_id": "22"},
                )
            )
            if publish_result and self._tracker is not None and publish_result.post_id:
                self._tracker.track_post(
                    publish_result.post_id,
                    "youtube",
                    niche_id=canonical_subniche,
                    content_type="ai_generated",
                )

        self._append_concept_history(
            {
                "fingerprint": fingerprint,
                "concept": creative_package.concept,
                "subniche": canonical_subniche,
                "run_dir": str(run_dir),
            }
        )

        return RestorationAgentRunResult(
            creative_package=creative_package,
            production=production,
            artifacts_dir=str(run_dir),
            publish_result=publish_result,
            fingerprint=fingerprint,
        )

    async def _build_creative_package(
        self,
        subniche: str,
        concept: str | None,
    ) -> RestorationCreativePackage:
        """Build creative package with brain or fallback."""
        if self._brain is not None:
            prompt = self._creative_prompt(subniche, concept)
            try:
                response = await self._brain.complete(prompt, "content_planning")
                payload = self._parse_json_block(response.content)
                return self._package_from_payload(payload, subniche)
            except Exception as exc:
                logger.warning(
                    "Brain creative package generation failed, falling back to default: %s",
                    exc,
                )
        return self._fallback_package(subniche, concept)

    def _creative_prompt(self, subniche: str, concept: str | None) -> str:
        """Generate brain prompt for creative package."""
        subjects = RestorationVocabulary.get_subjects(subniche)
        materials = RestorationVocabulary.get_materials(subniche)
        damage_profiles = RestorationVocabulary.get_damage_profiles(subniche)

        concept_hint = f"Concept: {concept}\n" if concept else ""

        return (
            "Create a restoration timelapse creative package as JSON only. "
            "Style: visual-only timelapse, no narration, satisfying transformation, native audio cues. "
            "Return fields: platform, niche, subniche, concept, subject, material, damage_profile, "
            "condition_start, finish_state, final_reveal_style, hook, "
            "beat_sheet (with phases array), title, description, hashtags, audio_status, risk_notes. "
            "Each phase in beat_sheet.phases must have: phase_name, duration_seconds, timelapse_speed, prompt, visual_notes, audio_cues. "
            "Use exactly 3-5 phases from: discovery, deep_cleaning, repair_or_rebuild, refinement_or_polish, final_reveal. "
            "Total duration should be 15, 20, or 30 seconds based on complexity (3 phases=15s, 4 phases=20s, 5 phases=30s). "
            "Every phase prompt must explicitly mention timelapse acceleration, continuity, no narration, and native audio cues. "
            "Timelapse speeds should range from 2.0 to 6.0 for work phases, 1.0 for reveal. "
            f"Subniche: {subniche}\n"
            f"{concept_hint}"
            f"Subject options: {', '.join(subjects[:5])}\n"
            f"Material options: {', '.join(materials[:5])}\n"
            f"Damage profiles: {', '.join(damage_profiles[:3])}\n"
        )

    @staticmethod
    def _parse_json_block(content: str) -> dict[str, Any]:
        """Parse JSON from brain response."""
        text = content.strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.startswith("json"):
                text = text[4:].strip()
        return json.loads(text)

    def _package_from_payload(
        self,
        payload: dict[str, Any],
        subniche: str,
    ) -> RestorationCreativePackage:
        """Convert brain payload to creative package."""
        beat_sheet_data = payload.get("beat_sheet", {})
        phases_data = beat_sheet_data.get("phases", [])
        if not phases_data:
            raise ValueError("beat_sheet.phases must include at least one phase")

        phases = [
            RestorationPhase(
                phase_name=str(p.get("phase_name", "")),
                duration_seconds=float(p.get("duration_seconds", 5.0)),
                timelapse_speed=float(p.get("timelapse_speed", 1.0)),
                prompt=str(p.get("prompt", "")),
                visual_notes=str(p.get("visual_notes", "")),
                audio_cues=str(p.get("audio_cues", "")),
            )
            for p in phases_data
        ]

        beat_sheet = RestorationBeatSheet(
            subniche=subniche,
            concept=str(payload.get("concept", "")),
            subject=str(payload.get("subject", "")),
            material=str(payload.get("material", "")),
            damage_profile=str(payload.get("damage_profile", "")),
            condition_start=str(payload.get("condition_start", "")),
            finish_state=str(payload.get("finish_state", "")),
            final_reveal_style=str(payload.get("final_reveal_style", "")),
            total_duration_seconds=float(
                beat_sheet_data.get("total_duration_seconds", sum(p.duration_seconds for p in phases))
            ),
            phases=phases,
            creative_notes=dict(beat_sheet_data.get("creative_notes", {})),
        )

        return RestorationCreativePackage(
            platform=str(payload.get("platform", "youtube_shorts")),
            niche="restorasi",
            subniche=subniche,
            concept=str(payload.get("concept", "")),
            subject=str(payload.get("subject", "")),
            material=str(payload.get("material", "")),
            damage_profile=str(payload.get("damage_profile", "")),
            condition_start=str(payload.get("condition_start", "")),
            finish_state=str(payload.get("finish_state", "")),
            final_reveal_style=str(payload.get("final_reveal_style", "")),
            hook=str(payload.get("hook", "")),
            beat_sheet=beat_sheet,
            title=str(payload.get("title", "")),
            description=str(payload.get("description", "")),
            hashtags=list(payload.get("hashtags", [])),
            audio_status=str(payload.get("audio_status", "planned")),
            risk_notes=dict(payload.get("risk_notes", {})),
        )

    def _fallback_package(
        self,
        subniche: str,
        concept: str | None,
    ) -> RestorationCreativePackage:
        """Generate fallback creative package without brain."""
        subjects = RestorationVocabulary.get_subjects(subniche)
        materials = RestorationVocabulary.get_materials(subniche)
        damage_profiles = RestorationVocabulary.get_damage_profiles(subniche)

        # Safe fallback values
        subject = concept or (random.choice(subjects) if subjects else "objek vintage")
        material = random.choice(materials) if materials else "material campuran"
        damage_profile = random.choice(damage_profiles) if damage_profiles else "rusak parah"
        condition_start = random.choice(RestorationVocabulary.CONDITION_START_TEMPLATES)
        finish_state = random.choice(RestorationVocabulary.FINISH_STATE_TEMPLATES)
        final_reveal_style = random.choice(RestorationVocabulary.REVEAL_STYLES)

        # Adaptive duration based on complexity: 15s (3 phases), 20s (4 phases), 30s (5 phases)
        if "objek-kecil" in subniche:
            num_phases = 3
            total_duration = 15
        elif "renovasi-rumah" in subniche:
            num_phases = 4
            total_duration = 20
        else:  # restorasi-mobil
            num_phases = 5
            total_duration = 30

        phases = self._build_fallback_phases(
            subniche, subject, material, damage_profile, num_phases, total_duration, final_reveal_style
        )

        beat_sheet = RestorationBeatSheet(
            subniche=subniche,
            concept=f"Restorasi {subject}",
            subject=subject,
            material=material,
            damage_profile=damage_profile,
            condition_start=condition_start,
            finish_state=finish_state,
            final_reveal_style=final_reveal_style,
            total_duration_seconds=float(total_duration),
            phases=phases,
            creative_notes={"generation": "fallback", "complexity": num_phases},
        )

        return RestorationCreativePackage(
            platform="youtube_shorts",
            niche="restorasi",
            subniche=subniche,
            concept=f"Restorasi {subject}",
            subject=subject,
            material=material,
            damage_profile=damage_profile,
            condition_start=condition_start,
            finish_state=finish_state,
            final_reveal_style=final_reveal_style,
            hook=f"Transformasi {subject} dari {condition_start} menjadi {finish_state}!",
            beat_sheet=beat_sheet,
            title=f"Restorasi {subject.title()} - Transformasi Luar Biasa",
            description=f"Saksikan proses restorasi {subject} yang mengalami {damage_profile}. "
            f"Dari {condition_start} hingga {finish_state}! #restorasi #timelapse",
            hashtags=["#restorasi", "#timelapse", "#satisfying", "#transformation"],
            audio_status="planned",
            risk_notes={"confidence": 0.7, "risk_level": "low", "safety_notes": []},
        )

    def _build_fallback_phases(
        self,
        subniche: str,
        subject: str,
        material: str,
        damage_profile: str,
        num_phases: int,
        total_duration: int,
        final_reveal_style: str,
    ) -> list[RestorationPhase]:
        """Build fallback phases with proper timelapse prompts."""
        phase_names = [
            "discovery",
            "deep_cleaning",
            "repair_or_rebuild",
            "refinement_or_polish",
            "final_reveal",
        ][:num_phases]

        duration_per_phase = total_duration / num_phases
        phases = []

        for phase_name in phase_names:
            actions = RestorationVocabulary.get_actions(phase_name)
            audio_cues = RestorationVocabulary.get_audio_cues(phase_name)

            action = random.choice(actions) if actions else phase_name
            audio = random.choice(audio_cues) if audio_cues else "ambient workshop sounds"

            timelapse_speed = 1.0 if phase_name == "final_reveal" else random.uniform(2.5, 5.0)

            prompt = self._build_phase_prompt(
                phase_name, subject, material, damage_profile, action, audio, timelapse_speed, final_reveal_style
            )

            phases.append(
                RestorationPhase(
                    phase_name=phase_name,
                    duration_seconds=duration_per_phase,
                    timelapse_speed=timelapse_speed,
                    prompt=prompt,
                    visual_notes=f"{action} on {material}",
                    audio_cues=audio,
                )
            )

        return phases

    @staticmethod
    def _build_phase_prompt(
        phase_name: str,
        subject: str,
        material: str,
        damage_profile: str,
        action: str,
        audio: str,
        timelapse_speed: float,
        final_reveal_style: str,
    ) -> str:
        """Build detailed phase prompt with timelapse and audio cues."""
        base_prompts = {
            "discovery": (
                f"Timelapse opening: close inspection of {subject} showing {damage_profile}. "
                f"Camera slowly pans across damaged {material}, revealing extent of work needed. "
                f"Multiple angles: overhead, close-up details, wide establishing shot. "
                f"Continuity: smooth camera movement, no cuts. No narration. "
                f"Native audio: {audio}, subtle ambient workshop atmosphere."
            ),
            "deep_cleaning": (
                f"Accelerated timelapse: {action} of {subject}. "
                f"Rapid sequence showing cleaning process on {material}, dirt and grime removal. "
                f"Visual progression: dirty to clean, multiple cleaning stages visible. "
                f"Timelapse speed {timelapse_speed:.1f}x. No narration. "
                f"Native audio: {audio}, satisfying cleaning sounds."
            ),
            "repair_or_rebuild": (
                f"Fast-motion timelapse: {action} on {subject}. "
                f"Hands working on {material}, tools in motion, structural repairs happening. "
                f"Show transformation: broken parts being fixed, reassembly process. "
                f"Timelapse acceleration {timelapse_speed:.1f}x, continuous workflow. No narration. "
                f"Native audio: {audio}, mechanical work sounds."
            ),
            "refinement_or_polish": (
                f"Timelapse finishing: {action} applied to {subject}. "
                f"Surface treatment on {material}, polishing, coating, final touches. "
                f"Visual evolution: rough to smooth, dull to shiny. "
                f"Accelerated {timelapse_speed:.1f}x, seamless progression. No narration. "
                f"Native audio: {audio}, finishing process sounds."
            ),
            "final_reveal": (
                f"Dramatic reveal: fully restored {subject} showcase. "
                f"{final_reveal_style}. Highlighting restored {material}. "
                f"Before-after comparison moments, detail close-ups of perfect finish. "
                f"Real-time speed, cinematic presentation. No narration. "
                f"Native audio: {audio}, satisfying completion atmosphere."
            ),
        }

        return base_prompts.get(
            phase_name,
            f"Timelapse: {action} on {subject}. No narration. Native audio: {audio}.",
        )

    @staticmethod
    def _validate_prompt(prompt: str) -> None:
        """Validate prompt meets quality guardrails."""
        prompt_lower = prompt.lower()
        
        # Check for no narration
        if "no narration" not in prompt_lower:
            raise PromptValidationError(f"Prompt missing 'no narration' constraint: {prompt[:100]}")
        
        # Check for timelapse/process language
        timelapse_keywords = ["timelapse", "accelerated", "fast-motion", "speed", "rapid", "progression"]
        if not any(keyword in prompt_lower for keyword in timelapse_keywords):
            raise PromptValidationError(f"Prompt missing timelapse/process language: {prompt[:100]}")
        
        # Check for audio intent
        if "audio" not in prompt_lower:
            raise PromptValidationError(f"Prompt missing native audio intent: {prompt[:100]}")

    @staticmethod
    def _validate_timing(production: RestorationProductionResult, beat_sheet: RestorationBeatSheet) -> None:
        """Validate timing after production and update status."""
        target_total = beat_sheet.total_duration_seconds
        actual_total = production.total_duration_seconds
        
        timing_notes = {
            "target_total_seconds": target_total,
            "actual_total_seconds": actual_total,
            "segment_timing": [],
        }
        
        max_deviation = 0.0
        for seg in production.segments:
            if seg.target_duration_seconds and seg.actual_duration_seconds:
                deviation = abs(seg.actual_duration_seconds - seg.target_duration_seconds)
                deviation_pct = (deviation / seg.target_duration_seconds) * 100
                max_deviation = max(max_deviation, deviation_pct)
                timing_notes["segment_timing"].append({
                    "index": seg.index,
                    "phase": seg.phase_name,
                    "target": seg.target_duration_seconds,
                    "actual": seg.actual_duration_seconds,
                    "deviation_pct": round(deviation_pct, 2),
                })
        
        # Determine status
        if max_deviation < 5.0:
            production.timing_status = "excellent"
        elif max_deviation < 10.0:
            production.timing_status = "good"
        elif max_deviation < 20.0:
            production.timing_status = "acceptable"
        else:
            production.timing_status = "needs_review"
        
        timing_notes["max_deviation_pct"] = round(max_deviation, 2)
        timing_notes["status"] = production.timing_status
        production.timing_notes = timing_notes

    @staticmethod
    def _compute_fingerprint(package: RestorationCreativePackage) -> str:
        """Compute unique fingerprint for concept."""
        content = f"{package.subniche}:{package.concept}:{package.subject}:{package.damage_profile}"
        return hashlib.sha256(content.encode()).hexdigest()[:16]

    def _append_concept_history(self, record: dict[str, Any]) -> None:
        """Append concept to history."""
        self._concept_history_path.parent.mkdir(parents=True, exist_ok=True)
        with self._concept_history_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")

    @staticmethod
    def _write_json(path: Path, payload: Any) -> None:
        """Write JSON to file."""
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    @staticmethod
    def _timestamped_slug(concept: str) -> str:
        """Generate timestamped slug from concept."""
        slug = (
            "_".join(
                part
                for part in "".join(c.lower() if c.isalnum() else " " for c in concept).split()[
                    :8
                ]
            )
            or "restoration"
        )
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        return f"{stamp}_{slug}"
