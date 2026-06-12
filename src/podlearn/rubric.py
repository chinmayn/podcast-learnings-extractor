from __future__ import annotations

import re
from dataclasses import dataclass

from podlearn.models import DimensionName, TranscriptSegment

GENERIC_PHRASES = {
    "work hard",
    "stay consistent",
    "believe in yourself",
    "never give up",
    "follow your passion",
}
ACTION_WORDS = {
    "measure",
    "test",
    "ship",
    "build",
    "write",
    "review",
    "decide",
    "prioritize",
    "iterate",
    "experiment",
    "validate",
}
EXPERTISE_MARKERS = {
    "we learned",
    "mistake",
    "after",
    "from running",
    "operating",
    "in production",
    "over years",
    "hard way",
}
NOVELTY_MARKERS = {"counterintuitive", "surprising", "instead of", "not just", "tradeoff"}


@dataclass
class RubricResult:
    dimensions: dict[DimensionName, int]
    total: int


def _has_any(text: str, words: set[str]) -> bool:
    return any(word in text for word in words)


def _contains_number(text: str) -> bool:
    return bool(re.search(r"\b\d+(?:\.\d+)?%?\b", text))


def score_rubric(
    learning: str,
    segment: TranscriptSegment,
    quote_present: bool,
    has_timestamp: bool,
) -> RubricResult:
    text = learning.lower()
    dimensions: dict[DimensionName, int] = {
        "novelty": 0,
        "specificity": 0,
        "practicality": 0,
        "expertise_depth": 0,
        "evidence_strength": 0,
        "memorability": 0,
    }

    if _has_any(text, NOVELTY_MARKERS):
        dimensions["novelty"] = 2
    elif len(text) > 45:
        dimensions["novelty"] = 1

    if _contains_number(text) or ":" in text or "because" in text:
        dimensions["specificity"] = 2
    elif len(text) > 45:
        dimensions["specificity"] = 1

    if _has_any(text, ACTION_WORDS):
        dimensions["practicality"] = 2
    elif "should" in text or "need to" in text:
        dimensions["practicality"] = 1

    if _has_any(text, EXPERTISE_MARKERS) or _has_any(segment.text.lower(), EXPERTISE_MARKERS):
        dimensions["expertise_depth"] = 2
    elif "because" in text or "therefore" in text or "we " in text:
        dimensions["expertise_depth"] = 1

    if quote_present and has_timestamp:
        dimensions["evidence_strength"] = 2
    elif quote_present or has_timestamp:
        dimensions["evidence_strength"] = 1

    if 45 <= len(learning) <= 180 and (";" in learning or "," in learning or _contains_number(text)):
        dimensions["memorability"] = 2
    elif 25 <= len(learning) <= 220:
        dimensions["memorability"] = 1

    if any(phrase in text for phrase in GENERIC_PHRASES):
        dimensions["novelty"] = min(dimensions["novelty"], 1)
        dimensions["expertise_depth"] = min(dimensions["expertise_depth"], 1)

    total = sum(dimensions.values())
    return RubricResult(dimensions=dimensions, total=total)


def weighted_score(dimensions: dict[DimensionName, int], weights: dict[DimensionName, float]) -> float:
    total_weight = sum(weights.values())
    if total_weight <= 0:
        return float(sum(dimensions.values()))
    weighted = 0.0
    for key, score in dimensions.items():
        weighted += score * weights[key]
    return weighted * (6.0 / total_weight)
