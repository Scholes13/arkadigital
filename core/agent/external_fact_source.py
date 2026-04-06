from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field


@dataclass(slots=True)
class SourceDocument:
    url: str
    title: str
    topic: str
    source_type: str
    raw_content: str
    clean_content: str
    language: str = "en"


@dataclass(slots=True)
class FactCard:
    claim: str
    summary: str
    subniche: str
    confidence: float = 0.5
    risk_level: str = "low"
    source_refs: list[str] = field(default_factory=list)
    entity_tags: list[str] = field(default_factory=list)


class EducationalFactSource:
    async def fetch_source_document(
        self,
        subniche: str,
        topic: str | None = None,
    ) -> SourceDocument:
        resolved_topic = topic or subniche.replace("-", " ").title()
        content = f"{resolved_topic} is the focus for {subniche}."
        slug = _slugify(resolved_topic)
        return SourceDocument(
            url=f"https://example.com/{slug}",
            title=resolved_topic,
            topic=resolved_topic,
            source_type="fallback",
            raw_content=content,
            clean_content=content,
            language="en",
        )

    def extract_fact_cards(
        self,
        document: SourceDocument,
        *,
        subniche: str,
    ) -> list[FactCard]:
        return [
            FactCard(
                claim=document.topic,
                summary=document.clean_content[:200],
                subniche=subniche,
                confidence=0.5,
                risk_level="low",
                source_refs=[document.url],
                entity_tags=[_slugify(document.topic)],
            )
        ]

    def canonical_topic_fingerprint(
        self,
        subniche: str,
        topic: str,
        fact_cards: list[FactCard],
    ) -> str:
        digest_source = "|".join(
            [subniche.strip().lower(), topic.strip().lower(), *(card.claim.lower() for card in fact_cards)]
        )
        digest = hashlib.sha1(digest_source.encode("utf-8")).hexdigest()[:12]
        return f"{subniche}:{_slugify(topic)}:{digest}"

    def is_duplicate_topic(
        self,
        subniche: str,
        topic: str,
        fact_cards: list[FactCard],
        existing_fingerprints: set[str],
    ) -> bool:
        return self.canonical_topic_fingerprint(
            subniche,
            topic,
            fact_cards,
        ) in existing_fingerprints


def _slugify(value: str) -> str:
    return re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9]+", "-", value.lower())).strip("-") or "topic"
