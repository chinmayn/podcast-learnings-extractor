from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

ProfileName = Literal["general", "founder_operator", "product", "investing", "operator_product"]
VerbosityName = Literal["concise", "standard", "deep"]
LocationBucket = Literal["early", "mid", "late"]
DimensionName = Literal[
    "novelty",
    "specificity",
    "practicality",
    "expertise_depth",
    "evidence_strength",
    "memorability",
]


@dataclass
class EpisodeMetadata:
    podcast_name: str
    episode_title: str
    episode_url: str | None = None
    published_date: str | None = None


@dataclass
class TranscriptSegment:
    text: str
    start_seconds: int | None = None
    end_seconds: int | None = None
    speaker: str | None = None
    raw_index: int = 0


@dataclass
class CandidateCard:
    learning: str
    why_principle: str
    why_context: str
    quote: str | None
    timestamp_start: int | None
    timestamp_end: int | None
    location_in_episode: LocationBucket
    speaker: str | None
    dimension_scores: dict[DimensionName, int]
    total_score: float
    low_confidence: bool


@dataclass
class Diagnostics:
    timestamp_coverage: float
    parse_quality: str
    cards_kept: int
    cards_dropped_low_signal: int
    low_confidence_count: int
    ad_drop_count: int
    model_calls_used: int
    model_call_cap: int
    partial_output: bool


@dataclass
class ExtractionReport:
    metadata: EpisodeMetadata
    profile: ProfileName
    verbosity: VerbosityName
    rubric_version: str
    low_extractable_signal: bool
    cards: list[CandidateCard] = field(default_factory=list)
    diagnostics: Diagnostics | None = None


@dataclass
class RuntimeConfig:
    profile: ProfileName
    verbosity: VerbosityName
    rubric_version: str
    threshold_rubric_pass: int
    minimum_cards: int
    max_model_calls: int
    chunk_tokens: int
    overlap_pct: int
    target_ranges: dict[str, tuple[int, int]]
    profile_weights: dict[ProfileName, dict[DimensionName, float]]
