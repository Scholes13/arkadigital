"""End-to-end educational facts Shorts orchestration service."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.publishers.base import Platform, PublishRequest, PublishResult

from core.agent.external_fact_source import EducationalFactSource, FactCard, SourceDocument
from core.agent.flow_short_runner import FlowShortRunner, ShortRunResult


logger = logging.getLogger(__name__)


class DuplicateTopicError(RuntimeError):
    pass


@dataclass
class CreativePackage:
    platform: str
    niche: str
    subniche: str
    topic: str
    hook: str
    fact_summary: list[str]
    risk_notes: dict[str, Any]
    segments: list[dict[str, str]]
    title: str
    description: str
    hashtags: list[str]
    source_url: str = ""


@dataclass
class AgentRunResult:
    source_document: SourceDocument
    fact_cards: list[FactCard]
    creative_package: CreativePackage
    production: ShortRunResult
    artifacts_dir: str
    publish_result: PublishResult | None = None


class EducationalShortsAgent:
    def __init__(
        self,
        *,
        fact_source: EducationalFactSource | None = None,
        brain: Any | None = None,
        short_runner: FlowShortRunner | None = None,
        publisher: Any | None = None,
        tracker: Any | None = None,
        output_dir: str | Path = "outputs/educational_shorts",
        topic_history_path: str | Path | None = None,
    ) -> None:
        self._fact_source = fact_source or EducationalFactSource()
        self._brain = brain
        self._short_runner = short_runner or FlowShortRunner(output_dir=output_dir)
        self._publisher = publisher
        self._tracker = tracker
        self._output_dir = Path(output_dir)
        self._output_dir.mkdir(parents=True, exist_ok=True)
        self._topic_history_path = Path(topic_history_path or (self._output_dir / "topic_history.jsonl"))

    async def run(
        self,
        *,
        subniche: str,
        topic: str | None = None,
        dry_run_publish: bool = True,
    ) -> AgentRunResult:
        source_document = await self._fact_source.fetch_source_document(subniche=subniche, topic=topic)
        fact_cards = self._fact_source.extract_fact_cards(source_document, subniche=subniche)
        creative_package = await self._build_creative_package(subniche, source_document, fact_cards)
        fingerprint = self._fact_source.canonical_topic_fingerprint(subniche, creative_package.topic, fact_cards)
        existing = self._load_existing_topic_fingerprints()
        if self._fact_source.is_duplicate_topic(subniche, creative_package.topic, fact_cards, existing):
            raise DuplicateTopicError(f"Duplicate topic blocked: {creative_package.topic}")

        run_dir = self._output_dir / self._timestamped_slug(creative_package.topic)
        run_dir.mkdir(parents=True, exist_ok=True)
        self._write_json(run_dir / "source_document.json", asdict(source_document))
        self._write_json(run_dir / "fact_cards.json", [asdict(card) for card in fact_cards])
        self._write_json(run_dir / "creative_package.json", asdict(creative_package))

        prompts = [segment["prompt"] for segment in creative_package.segments]
        production = await self._short_runner.run(title=creative_package.title, prompts=prompts)
        self._write_json(run_dir / "production.json", {
            "project_id": production.project_id,
            "final_video_path": production.final_video_path,
            "segments": [self._serialize_short_segment(segment) for segment in production.segments],
        })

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
                    metadata={"privacy": "public", "category_id": "27"},
                )
            )
            if publish_result and self._tracker is not None and publish_result.post_id:
                self._tracker.track_post(
                    publish_result.post_id,
                    "youtube",
                    niche_id=f"educational_facts:{subniche}",
                    content_type="ai_generated",
                )

        self._append_topic_history({
            "fingerprint": fingerprint,
            "topic": creative_package.topic,
            "subniche": subniche,
            "run_dir": str(run_dir),
        })

        return AgentRunResult(
            source_document=source_document,
            fact_cards=fact_cards,
            creative_package=creative_package,
            production=production,
            artifacts_dir=str(run_dir),
            publish_result=publish_result,
        )

    async def _build_creative_package(
        self,
        subniche: str,
        source_document: SourceDocument,
        fact_cards: list[FactCard],
    ) -> CreativePackage:
        if self._brain is not None:
            prompt = self._creative_prompt(subniche, source_document, fact_cards)
            try:
                response = await self._brain.complete(prompt, "content_planning")
                payload = self._parse_json_block(response.content)
                return self._package_from_payload(payload, subniche, source_document)
            except Exception as exc:
                logger.warning(
                    "Brain creative package generation failed, falling back to default: %s", exc
                )
        return self._fallback_package(subniche, source_document, fact_cards)

    def _creative_prompt(
        self,
        subniche: str,
        source_document: SourceDocument,
        fact_cards: list[FactCard],
    ) -> str:
        facts = "\n".join(f"- {card.summary}" for card in fact_cards[:3])
        return (
            "Create a YouTube Shorts creative package as JSON only. "
            "Style: fast montage factual, curiosity-driven, visually dense, mobile-first. "
            "Return fields: platform, niche, subniche, topic, hook, fact_summary, risk_notes, segments, title, description, hashtags. "
            "Use exactly 3 segments. Each segment must be an object with prompt. "
            "Every segment prompt must describe 4-6 micro-shots inside the clip, rapid visual transitions, strong camera movement, and native audio cues. "
            "Include sound design intent such as whoosh transitions, impact hits, ambient factual narrator energy, and short musical rises. "
            "Avoid static single-shot prompts. Make each segment feel like a mini montage with multiple visual beats. "
            f"Subniche: {subniche}\n"
            f"Source title: {source_document.title}\n"
            f"Source URL: {source_document.url}\n"
            f"Facts:\n{facts}\n"
        )

    @staticmethod
    def _parse_json_block(content: str) -> dict[str, Any]:
        text = content.strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.startswith("json"):
                text = text[4:].strip()
        return json.loads(text)

    @staticmethod
    def _package_from_payload(payload: dict[str, Any], subniche: str, source_document: SourceDocument) -> CreativePackage:
        topic = str(payload.get("topic") or source_document.title)
        hook = str(payload.get("hook") or "Did you know this surprising fact?")
        fact_summary = list(payload.get("fact_summary") or [])
        raw_segments = list(payload.get("segments") or [])
        return CreativePackage(
            platform=str(payload.get("platform") or "youtube_shorts"),
            niche=str(payload.get("niche") or "educational_facts"),
            subniche=str(payload.get("subniche") or subniche),
            topic=topic,
            hook=hook,
            fact_summary=fact_summary,
            risk_notes=dict(payload.get("risk_notes") or {"confidence": 0.7, "risk_level": "low", "safety_notes": []}),
            segments=EducationalShortsAgent._normalize_segments(raw_segments, topic=topic, hook=hook, facts=fact_summary),
            title=str(payload.get("title") or source_document.title),
            description=str(payload.get("description") or source_document.clean_content[:160]),
            hashtags=list(payload.get("hashtags") or ["#facts", "#shorts"]),
            source_url=source_document.url,
        )

    @staticmethod
    def _fallback_package(
        subniche: str,
        source_document: SourceDocument,
        fact_cards: list[FactCard],
    ) -> CreativePackage:
        summaries = [card.summary for card in fact_cards[:3]] or [source_document.clean_content[:120]]
        topic = source_document.topic or source_document.title
        hook = f"A surprising {subniche.replace('-', ' ')} fact: {summaries[0]}"
        return CreativePackage(
            platform="youtube_shorts",
            niche="educational_facts",
            subniche=subniche,
            topic=topic,
            hook=hook,
            fact_summary=summaries,
            risk_notes={"confidence": 0.7, "risk_level": fact_cards[0].risk_level if fact_cards else "low", "safety_notes": []},
            segments=EducationalShortsAgent._normalize_segments(
                [
                    {"prompt": f"Cinematic educational short opening about {topic}. {summaries[0]}"},
                    {"prompt": f"Reveal the surprising explanation for {topic}. {summaries[min(1, len(summaries)-1)]}"},
                    {"prompt": f"Conclude the short with a memorable payoff about {topic}. {summaries[min(2, len(summaries)-1)]}"},
                ],
                topic=topic,
                hook=hook,
                facts=summaries,
            ),
            title=topic,
            description=" ".join(summaries),
            hashtags=["#facts", "#trivia", "#shorts"],
            source_url=source_document.url,
        )

    @staticmethod
    def _normalize_segments(
        segments: list[dict[str, str]],
        *,
        topic: str,
        hook: str,
        facts: list[str],
    ) -> list[dict[str, str]]:
        normalized: list[dict[str, str]] = []
        total = max(len(segments), 1)
        fact_a = facts[0] if facts else topic
        fact_b = facts[1] if len(facts) > 1 else fact_a
        fact_c = facts[2] if len(facts) > 2 else fact_b
        stage_notes = [
            f"Hook montage: open with the bold claim '{hook}', then rapid cut visuals that reveal {fact_a}",
            f"Explanation montage: escalate the curiosity with layered reveals about {fact_b}",
            f"Payoff montage: land the memorable conclusion and twist around {fact_c}",
        ]
        for index, segment in enumerate(segments[:3]):
            base_prompt = str(segment.get("prompt") or "").strip()
            note = stage_notes[min(index, len(stage_notes) - 1)]
            enhanced = (
                f"{base_prompt} {note}. Build this as a fast montage factual short with 4-6 micro-shots, "
                "match cuts, whip pans, push-ins, rotating object reveals, close-up detail shots, map or archive insert feel when relevant, "
                "and visually dense pacing. Native audio: factual narrator energy, subtle cinematic bed, whoosh transitions, impact hits, and short music rises."
            ).strip()
            normalized.append({"prompt": enhanced})
        while len(normalized) < 3:
            index = len(normalized)
            note = stage_notes[min(index, len(stage_notes) - 1)]
            normalized.append({
                "prompt": (
                    f"{note}. Build this as a fast montage factual short with 4-6 micro-shots, rapid camera motion, strong reveal beats, and native audio cues."
                )
            })
        return normalized

    def _load_existing_topic_fingerprints(self) -> set[str]:
        if not self._topic_history_path.exists():
            return set()
        fingerprints: set[str] = set()
        for line in self._topic_history_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                fingerprints.add(json.loads(line)["fingerprint"])
            except Exception:
                continue
        return fingerprints

    def _append_topic_history(self, record: dict[str, Any]) -> None:
        self._topic_history_path.parent.mkdir(parents=True, exist_ok=True)
        with self._topic_history_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")

    @staticmethod
    def _serialize_short_segment(segment: Any) -> dict[str, Any]:
        payload = asdict(segment)
        output_path = payload.pop("video_path", getattr(segment, "output_path", ""))
        duration_seconds = payload.pop(
            "actual_duration_seconds",
            getattr(segment, "duration_seconds", 0.0),
        )
        payload["output_path"] = output_path
        payload["duration_seconds"] = duration_seconds or 0.0
        return payload

    @staticmethod
    def _write_json(path: Path, payload: Any) -> None:
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    @staticmethod
    def _timestamped_slug(topic: str) -> str:
        slug = "_".join(part for part in "".join(c.lower() if c.isalnum() else " " for c in topic).split()[:8]) or "short"
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        return f"{stamp}_{slug}"
