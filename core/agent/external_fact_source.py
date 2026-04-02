"""External educational fact sourcing and topic deduplication."""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
import re
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable
from urllib.parse import quote
from urllib.request import Request, urlopen


_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "before", "by", "for", "from",
    "in", "into", "is", "it", "less", "of", "on", "or", "than", "that",
    "the", "their", "this", "to", "under", "was", "with",
}

_DEFAULT_SEED_TERMS: dict[str, list[str]] = {
    "world-facts": ["Wikipedia:Bananas", "Wikipedia:Honey", "Wikipedia:Mount Everest"],
    "history-war": ["Wikipedia:Battle of Karansebes", "Wikipedia:Anglo-Zanzibar War", "Wikipedia:Trojan Horse"],
    "science": ["Wikipedia:Octopus", "Wikipedia:Lightning", "Wikipedia:Black hole"],
    "geography": ["Wikipedia:Sahara", "Wikipedia:Dead Sea", "Wikipedia:Amazon River"],
    "weird-facts": ["Wikipedia:Tardigrade", "Wikipedia:Platypus", "Wikipedia:Axolotl"],
}


@dataclass
class SourceDocument:
    """Wikipedia source document with extracted content."""
    url: str
    title: str
    topic: str
    source_type: str
    raw_content: str
    clean_content: str
    language: str = "en"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class FactCard:
    """Educational fact extracted from a source document."""
    claim: str
    summary: str
    subniche: str
    confidence: float
    risk_level: str
    source_refs: list[str]
    entity_tags: list[str] = field(default_factory=list)


class EducationalFactSource:
    """Fetches educational facts from Wikipedia and provides topic deduplication."""
    
    def __init__(
        self,
        request_fn: Callable[[str], Awaitable[dict[str, Any]]] | None = None,
        seed_terms: dict[str, list[str]] | None = None,
        rng: random.Random | None = None,
    ) -> None:
        self._request_fn = request_fn or self._default_request
        self._seed_terms = seed_terms or _DEFAULT_SEED_TERMS
        self._rng = rng or random.Random()

    async def fetch_source_document(
        self,
        subniche: str,
        topic: str | None = None,
    ) -> SourceDocument:
        query = topic or self._choose_seed(subniche)
        url = self._build_url(query)
        payload = await self._request_fn(url)
        title = str(payload.get("title") or query).strip()
        extract = str(payload.get("extract") or payload.get("description") or "").strip()
        page_url = (
            payload.get("content_urls", {})
            .get("desktop", {})
            .get("page", url)
        )
        clean_content = self._normalize_text(extract)
        return SourceDocument(
            url=page_url,
            title=title,
            topic=title,
            source_type="wikipedia",
            raw_content=extract,
            clean_content=clean_content,
            metadata={"query": query},
        )

    def extract_fact_cards(self, document: SourceDocument, subniche: str) -> list[FactCard]:
        sentences = [
            s.strip() for s in re.split(r"(?<=[.!?])\s+", document.clean_content) if s.strip()
        ]
        cards: list[FactCard] = []
        for sentence in sentences[:5]:
            words = sentence.split()
            if len(words) < 4:
                continue
            cards.append(
                FactCard(
                    claim=sentence,
                    summary=sentence,
                    subniche=subniche,
                    confidence=0.75,
                    risk_level=self._risk_for_subniche(subniche),
                    source_refs=[document.url],
                    entity_tags=self._extract_entities(document.title, sentence),
                )
            )
        if not cards and document.clean_content:
            cards.append(
                FactCard(
                    claim=document.clean_content,
                    summary=document.clean_content,
                    subniche=subniche,
                    confidence=0.6,
                    risk_level=self._risk_for_subniche(subniche),
                    source_refs=[document.url],
                    entity_tags=self._extract_entities(document.title, document.clean_content),
                )
            )
        return cards

    def canonical_topic_fingerprint(
        self,
        subniche: str,
        topic: str,
        fact_cards: list[FactCard],
    ) -> str:
        tokens = self._normalize_topic_tokens(topic)
        for card in fact_cards:
            tokens.extend(self._normalize_topic_tokens(card.summary))
        unique_tokens = sorted(set(tokens))[:16]
        digest = hashlib.sha256(" ".join(unique_tokens).encode("utf-8")).hexdigest()[:16]
        return f"{subniche}:{digest}"

    def is_duplicate_topic(
        self,
        subniche: str,
        topic: str,
        fact_cards: list[FactCard],
        existing_fingerprints: set[str] | list[str],
    ) -> bool:
        fingerprint = self.canonical_topic_fingerprint(subniche, topic, fact_cards)
        return fingerprint in set(existing_fingerprints)

    def _choose_seed(self, subniche: str) -> str:
        options = self._seed_terms.get(subniche) or self._seed_terms["world-facts"]
        return self._rng.choice(options)

    @staticmethod
    def _build_url(query: str) -> str:
        term = query.removeprefix("Wikipedia:")
        return f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(term)}"

    @staticmethod
    def _normalize_text(text: str) -> str:
        return re.sub(r"\s+", " ", text).strip()

    @staticmethod
    def _extract_entities(title: str, sentence: str) -> list[str]:
        candidates = {title.strip()}
        candidates.update(re.findall(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\b", sentence))
        return [c for c in sorted(candidates) if c]

    @staticmethod
    def _risk_for_subniche(subniche: str) -> str:
        return "medium" if subniche == "history-war" else "low"

    @staticmethod
    def _normalize_topic_tokens(text: str) -> list[str]:
        words = re.findall(r"[a-z0-9]+", text.lower())
        return [word for word in words if word not in _STOPWORDS]

    @staticmethod
    async def _default_request(url: str) -> dict[str, Any]:
        request = Request(url, headers={"User-Agent": "ArkaBot/0.1 (educational-facts-agent)"})
        
        def _blocking_fetch() -> dict[str, Any]:
            with urlopen(request, timeout=20) as response:  # noqa: S310
                return json.loads(response.read().decode("utf-8"))
        
        return await asyncio.to_thread(_blocking_fetch)
