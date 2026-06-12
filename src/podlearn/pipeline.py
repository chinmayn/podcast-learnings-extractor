from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import cast

from podlearn.chunking import chunk_segments
from podlearn.models import (
    CandidateCard,
    DimensionName,
    Diagnostics,
    EpisodeMetadata,
    ExtractionReport,
    LocationBucket,
    ProfileName,
    RuntimeConfig,
    TranscriptSegment,
    VerbosityName,
)
from podlearn.rubric import score_rubric, weighted_score
from podlearn.transcript import parse_quality_label, speaker_is_confident, timestamp_coverage
from podlearn.utils import clean_quote, estimate_tokens, location_from_ratio


@dataclass
class PreflightInfo:
    token_count: int
    size_tier: str
    expected_call_range: str
    projected_calls: int
    hard_cap: int


@dataclass
class PipelineResult:
    report: ExtractionReport
    draft_cards: list[CandidateCard]


GENERIC_HINTS = {"work hard", "stay consistent", "never give up", "follow your passion"}
LOW_VALUE_SECTION_TITLES = {
    "introduction",
    "transcript",
    "closing",
    "outro",
}
OPERATOR_SIGNAL_TERMS = {
    "agent",
    "ai",
    "workflow",
    "market",
    "customer",
    "product",
    "pricing",
    "distribution",
    "infrastructure",
    "permission",
    "identity",
    "security",
    "context",
    "search",
    "eval",
    "founder",
    "ceo",
    "manager",
    "consumer",
    "enterprise",
    "revenue",
    "cost",
    "scale",
    "risk",
    "model",
}
FILLER_PREFIX = re.compile(
    r"^(yeah|yes|no|okay|well|so|um|uh|i mean|you know|like|right)[,.\s]+",
    re.IGNORECASE,
)


@dataclass
class InsightBlock:
    title: str | None
    text: str
    start_seconds: int | None
    end_seconds: int | None
    speaker: str | None
    raw_index: int
    score: int


def _size_tier(token_count: int) -> str:
    if token_count < 4000:
        return "short"
    if token_count <= 12000:
        return "medium"
    return "long"


def _expected_call_range(size_tier: str) -> str:
    if size_tier == "short":
        return "3-6"
    if size_tier == "medium":
        return "6-10"
    return "10-12"


def build_preflight(segments: list[TranscriptSegment], config: RuntimeConfig) -> PreflightInfo:
    text = "\n".join(seg.text for seg in segments)
    token_count = estimate_tokens(text)
    size_tier = _size_tier(token_count)
    chunks = chunk_segments(segments, config.chunk_tokens, config.overlap_pct)
    projected = len(chunks) + 1 if chunks else 1
    return PreflightInfo(
        token_count=token_count,
        size_tier=size_tier,
        expected_call_range=_expected_call_range(size_tier),
        projected_calls=projected,
        hard_cap=config.max_model_calls,
    )


def _segment_signal(segment: TranscriptSegment) -> int:
    text = segment.text.lower()
    score = 0
    if any(marker in text for marker in ("lesson", "mistake", "framework", "strategy", "because")):
        score += 3
    if re.search(r"\b\d+(?:\.\d+)?%?\b", text):
        score += 2
    if len(segment.text) >= 60:
        score += 1
    if any(marker in text for marker in ("we learned", "hard way", "in production", "tradeoff")):
        score += 2
    if any(phrase in text for phrase in GENERIC_HINTS):
        score -= 2
    return score


def _word_count(text: str) -> int:
    return len(re.findall(r"\b[\w'$-]+\b", text))


def _sentence_split(text: str) -> list[str]:
    raw_sentences = re.split(r"(?<=[.!?])\s+", text)
    sentences: list[str] = []
    for sentence in raw_sentences:
        cleaned = re.sub(r"\s+", " ", sentence).strip(" -")
        cleaned = FILLER_PREFIX.sub("", cleaned).strip()
        if cleaned:
            sentences.append(cleaned)
    return sentences


def _looks_like_section_title(text: str) -> bool:
    if text.lower() in LOW_VALUE_SECTION_TITLES:
        return True
    if text.endswith((".", "?", "!", ",")):
        return False
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9'&-]*", text)
    if len(words) < 2 or len(words) > 12 or len(text) > 90:
        return False
    titleish = sum(
        1
        for word in words
        if word[0].isupper()
        or word.isupper()
        or word.lower() in {"and", "or", "of", "the", "a", "an", "to", "for", "in", "on"}
    )
    return (titleish / len(words)) >= 0.65


def _is_low_value_title(title: str | None) -> bool:
    if not title:
        return False
    lowered = title.lower()
    if lowered in LOW_VALUE_SECTION_TITLES:
        return True
    if " - " in title and _word_count(title) <= 9:
        return True
    if "copyright" in lowered or lowered.startswith("page "):
        return True
    return False


def _block_signal(title: str | None, text: str) -> int:
    lowered = text.lower()
    score = 0
    if title and not _is_low_value_title(title):
        score += 4
    score += min(5, sum(1 for term in OPERATOR_SIGNAL_TERMS if term in lowered))
    score += min(4, len(re.findall(r"\b\d+(?:\.\d+)?%?\b|\$\d", text)))
    if any(marker in lowered for marker in ("because", "problem", "tradeoff", "mistake", "risk", "hard", "counterintuitive")):
        score += 3
    if any(marker in lowered for marker in ("we learned", "we changed", "we built", "we launched", "in production")):
        score += 2
    if _word_count(text) >= 80:
        score += 2
    if "?" in text and _word_count(text) < 80:
        score -= 2
    if any(phrase in lowered for phrase in GENERIC_HINTS):
        score -= 4
    return score


def _preferred_speaker(segments: list[TranscriptSegment]) -> str | None:
    counts: dict[str, int] = {}
    for segment in segments:
        if not segment.speaker:
            continue
        counts[segment.speaker] = counts.get(segment.speaker, 0) + _word_count(segment.text)
    if not counts:
        return None
    speaker, count = max(counts.items(), key=lambda item: item[1])
    return speaker if count >= 100 else None


def _should_skip_for_operator_block(segment: TranscriptSegment, preferred_speaker: str | None) -> bool:
    if not preferred_speaker or not segment.speaker or segment.speaker == preferred_speaker:
        return False
    if segment.text.endswith("?"):
        return True
    if _word_count(segment.text) < 45:
        return True
    lowered = segment.text.lower()
    if any(
        phrase in lowered
        for phrase in (
            "what advice would you",
            "can you talk",
            "i'm curious",
            "before we",
            "welcome",
        )
    ):
        return True
    return False


def _build_insight_blocks(
    segments: list[TranscriptSegment], preferred_speaker: str | None = None
) -> list[InsightBlock]:
    blocks: list[InsightBlock] = []
    current_title: str | None = None
    current_parts: list[str] = []
    current_start: int | None = None
    current_end: int | None = None
    current_speaker: str | None = None
    current_index = 0

    def flush_current() -> None:
        nonlocal current_parts, current_start, current_end, current_speaker, current_index
        if not current_parts:
            return
        text = re.sub(r"\s+", " ", " ".join(current_parts)).strip()
        if _word_count(text) >= 35 and not _is_low_value_title(current_title):
            score = _block_signal(current_title, text)
            blocks.append(
                InsightBlock(
                    title=current_title,
                    text=text,
                    start_seconds=current_start,
                    end_seconds=current_end,
                    speaker=current_speaker,
                    raw_index=current_index,
                    score=score,
                )
            )
        current_parts = []
        current_start = None
        current_end = None
        current_speaker = None

    for segment in segments:
        if _looks_like_section_title(segment.text):
            if _is_low_value_title(segment.text):
                if not current_parts:
                    current_title = segment.text
                continue
            flush_current()
            current_title = segment.text
            current_index = segment.raw_index
            continue
        if _should_skip_for_operator_block(segment, preferred_speaker):
            continue
        if not current_parts:
            current_start = segment.start_seconds
            current_end = segment.end_seconds
            current_speaker = segment.speaker
            current_index = segment.raw_index
        elif segment.end_seconds is not None:
            current_end = segment.end_seconds
        current_parts.append(segment.text)
    flush_current()

    if blocks:
        return blocks

    window: list[TranscriptSegment] = []
    for segment in segments:
        window.append(segment)
        if sum(_word_count(item.text) for item in window) >= 160:
            text = " ".join(item.text for item in window)
            blocks.append(
                InsightBlock(
                    title=None,
                    text=text,
                    start_seconds=window[0].start_seconds,
                    end_seconds=window[-1].end_seconds,
                    speaker=window[0].speaker,
                    raw_index=window[0].raw_index,
                    score=_block_signal(None, text),
                )
            )
            window = []
    if window:
        text = " ".join(item.text for item in window)
        blocks.append(
            InsightBlock(
                title=None,
                text=text,
                start_seconds=window[0].start_seconds,
                end_seconds=window[-1].end_seconds,
                speaker=window[0].speaker,
                raw_index=window[0].raw_index,
                score=_block_signal(None, text),
            )
        )
    return blocks


def _sentence_score(sentence: str) -> int:
    lowered = sentence.lower()
    score = 0
    words = _word_count(sentence)
    if 12 <= words <= 42:
        score += 3
    elif words > 70:
        score -= 2
    score += min(4, len(re.findall(r"\b\d+(?:\.\d+)?%?\b|\$\d", sentence)))
    if any(term in lowered for term in OPERATOR_SIGNAL_TERMS):
        score += 3
    if any(marker in lowered for marker in ("because", "problem", "tradeoff", "mistake", "risk", "learned", "changed", "launched")):
        score += 3
    if sentence.endswith("?"):
        score -= 8
    if any(
        phrase in lowered
        for phrase in (
            "what advice would you",
            "can you talk",
            "i'm curious",
            "before we hit",
            "welcome to",
            "you said historically",
            "it comes to mind when you talk",
        )
    ):
        score -= 8
    if any(phrase in lowered for phrase in GENERIC_HINTS):
        score -= 5
    return score


def _select_evidence_sentences(text: str, limit: int = 3) -> list[str]:
    candidates = [
        (idx, sentence, _sentence_score(sentence))
        for idx, sentence in enumerate(_sentence_split(text))
        if 45 <= len(sentence) <= 300 and _sentence_score(sentence) > -4
    ]
    ranked = sorted(candidates, key=lambda item: item[2], reverse=True)
    selected = sorted(ranked[:limit], key=lambda item: item[0])
    return [_trim_sentence(sentence, 260) for _, sentence, _ in selected]


def _trim_sentence(sentence: str, limit: int) -> str:
    cleaned = re.sub(r"\s+", " ", sentence).strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 3].rsplit(" ", 1)[0].rstrip(" ,;:") + "..."


def _fallback_headline(text: str) -> str:
    sentences = _select_evidence_sentences(text, limit=1) or _sentence_split(text)[:1]
    if not sentences:
        return "Operator Lesson"
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9'&-]*", sentences[0])
    headline_words = words[:6] if len(words) >= 4 else words
    title = " ".join(word if word.isupper() else word.capitalize() for word in headline_words)
    return title.strip() or "Operator Lesson"


def _headline_for_block(block: InsightBlock) -> str:
    if block.title and not _is_low_value_title(block.title):
        title = re.sub(r"\s+", " ", block.title).strip(" -")
        if len(title) <= 80:
            return title
        return title[:77].rsplit(" ", 1)[0] + "..."
    return _fallback_headline(block.text)


def _operator_implication(headline: str, text: str) -> str:
    headline_lower = headline.lower()
    combined = f"{headline} {text}".lower()
    if "context" in headline_lower or "search" in headline_lower:
        return (
            "The durable product problem is context selection, not merely larger context windows; "
            "winning systems know what to retrieve, when to keep searching, and when to admit uncertainty."
        )
    if "agent" in headline_lower and any(
        term in combined for term in ("identity", "permission", "security", "governance", "access")
    ):
        return (
            "The operator lesson is that agent products need identity, permissions, auditability, "
            "and workspace boundaries as first-class product surfaces."
        )
    if "agent" in headline_lower or "workflow" in headline_lower:
        return (
            "The general lesson is that agents do not just automate old workflows; teams have to "
            "redesign the work around supervision, context, and handoffs."
        )
    if "consumer ai" in headline_lower or "consumer" in headline_lower:
        return (
            "The product lesson is that consumer AI needs business model, distribution, design, "
            "culture, and trust, not just model capability."
        )
    if "founder" in headline_lower or "ceo" in headline_lower or "manager" in headline_lower:
        return (
            "The operating lesson is to stay close enough to the work to train judgment before "
            "delegating it."
        )
    if "hawaii" in headline_lower or "crawl" in headline_lower or "pricing" in headline_lower or "conversion" in headline_lower:
        return (
            "The transferable lesson is to shrink the problem until the metric, customer behavior, "
            "and product change are visible in the same room."
        )
    if "eval" in headline_lower or "benchmark" in headline_lower:
        return (
            "The product lesson is that evals become part of the product surface when reliability "
            "is what customers are buying."
        )
    return (
        "The transferable lesson is to turn the anecdote into an operating constraint: the value "
        "comes from changing the system, not merely agreeing with the point."
    )


def _operator_card_from_block(
    block: InsightBlock,
    profile: ProfileName,
    config: RuntimeConfig,
    total_segments: int,
) -> CandidateCard:
    headline = _headline_for_block(block)
    evidence = _select_evidence_sentences(block.text)
    context = " ".join(evidence[:2]) if evidence else _trim_sentence(block.text, 360)
    implication = _operator_implication(headline, block.text)
    quote = None
    if evidence and any(marker in evidence[0] for marker in ('"', "“", "”")):
        quote = clean_quote(evidence[0], limit=220)
    proxy_segment = TranscriptSegment(
        text=block.text,
        start_seconds=block.start_seconds,
        end_seconds=block.end_seconds,
        speaker=block.speaker,
        raw_index=block.raw_index,
    )
    rubric = score_rubric(
        learning=f"{headline}. {context} {implication}",
        segment=proxy_segment,
        quote_present=quote is not None,
        has_timestamp=block.start_seconds is not None,
    )
    total_score = _profile_rank(rubric.total, rubric.dimensions, profile, config) + (block.score * 0.25)
    return CandidateCard(
        learning=headline,
        why_principle=context,
        why_context=implication,
        quote=quote,
        timestamp_start=block.start_seconds,
        timestamp_end=block.end_seconds,
        location_in_episode=cast(LocationBucket, location_from_ratio(block.raw_index, total_segments)),
        speaker=block.speaker if speaker_is_confident(block.speaker) else None,
        dimension_scores=rubric.dimensions,
        total_score=total_score,
        low_confidence=not evidence and block.start_seconds is None,
    )


def _derive_learning(text: str) -> str:
    sentence = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)[0]
    sentence = sentence.strip(" -")
    if len(sentence) > 200:
        sentence = sentence[:200].rstrip() + "..."
    return sentence


def _derive_why(learning: str, segment: TranscriptSegment) -> tuple[str, str]:
    principle = f"Principle: {learning}"
    context = "Context: Shared as an experience-backed point in the episode discussion."
    if segment.speaker:
        context = f"Context: Shared in discussion by {segment.speaker}."
    return principle, context


def _maybe_quote(segment: TranscriptSegment) -> str | None:
    if len(segment.text) < 45:
        return None
    return clean_quote(segment.text, limit=240)


def _normalize_for_dedupe(text: str) -> str:
    stripped = re.sub(r"[^a-z0-9 ]", "", text.lower())
    return re.sub(r"\s+", " ", stripped).strip()


def _is_duplicate(candidate: str, selected: list[str]) -> bool:
    norm = _normalize_for_dedupe(candidate)
    if norm in selected:
        return True
    for existing in selected:
        if SequenceMatcher(a=norm, b=existing).ratio() >= 0.88:
            return True
    return False


def _profile_rank(
    base_score: int,
    dimensions: dict[DimensionName, int],
    profile: ProfileName,
    config: RuntimeConfig,
) -> float:
    weights = config.profile_weights[profile]
    return weighted_score(dimensions, weights) + (base_score * 0.1)


def _target_range(token_count: int, config: RuntimeConfig) -> tuple[int, int]:
    tier = _size_tier(token_count)
    return config.target_ranges[tier]


def _run_operator_pipeline(
    metadata: EpisodeMetadata,
    segments: list[TranscriptSegment],
    config: RuntimeConfig,
    profile: ProfileName,
    verbosity: VerbosityName,
    preflight: PreflightInfo,
) -> PipelineResult:
    _, upper_target = _target_range(preflight.token_count, config)
    if verbosity == "concise":
        target = min(7, upper_target)
    else:
        target = min(12, upper_target)

    preferred_speaker = _preferred_speaker(segments)
    blocks = _build_insight_blocks(segments, preferred_speaker=preferred_speaker)
    has_titled_blocks = any(block.title and not _is_low_value_title(block.title) for block in blocks)
    cards = [
        _operator_card_from_block(block, profile, config, len(segments))
        for block in blocks
        if block.score >= 5 and (not has_titled_blocks or block.title is not None)
    ]

    deduped: list[CandidateCard] = []
    seen: list[str] = []
    for card in sorted(cards, key=lambda c: c.total_score, reverse=True):
        if _is_duplicate(card.learning, seen):
            continue
        seen.append(_normalize_for_dedupe(card.learning))
        deduped.append(card)

    final_cards = deduped[:target]
    dropped_low_signal = max(0, len(blocks) - len(cards))
    low_conf_count = sum(1 for card in final_cards if card.low_confidence)
    coverage = timestamp_coverage(segments)

    report = ExtractionReport(
        metadata=metadata,
        profile=profile,
        verbosity=verbosity,
        rubric_version=config.rubric_version,
        low_extractable_signal=len(final_cards) < config.minimum_cards,
        cards=final_cards,
        diagnostics=Diagnostics(
            timestamp_coverage=coverage,
            parse_quality=parse_quality_label(coverage),
            cards_kept=len(final_cards),
            cards_dropped_low_signal=dropped_low_signal,
            low_confidence_count=low_conf_count,
            ad_drop_count=0,
            model_calls_used=1,
            model_call_cap=config.max_model_calls,
            partial_output=False,
        ),
    )
    return PipelineResult(report=report, draft_cards=final_cards)


def run_pipeline(
    metadata: EpisodeMetadata,
    segments: list[TranscriptSegment],
    config: RuntimeConfig,
    profile: ProfileName,
    verbosity: VerbosityName,
) -> PipelineResult:
    preflight = build_preflight(segments, config)
    if profile == "operator_product" or config.rubric_version.startswith("v2"):
        return _run_operator_pipeline(metadata, segments, config, profile, verbosity, preflight)

    lower_target, upper_target = _target_range(preflight.token_count, config)

    chunks = chunk_segments(segments, config.chunk_tokens, config.overlap_pct)
    partial_output = False
    if len(chunks) + 1 > config.max_model_calls:
        max_chunks = max(1, config.max_model_calls - 1)
        chunks = chunks[:max_chunks]
        partial_output = True

    model_calls_used = (len(chunks) + 1) if chunks else 1

    candidates: list[CandidateCard] = []
    for chunk in chunks:
        ranked = sorted(chunk.segments, key=_segment_signal, reverse=True)
        for segment in ranked[:3]:
            learning = _derive_learning(segment.text)
            why_principle, why_context = _derive_why(learning, segment)
            quote = _maybe_quote(segment)
            location = cast(LocationBucket, location_from_ratio(segment.raw_index, len(segments)))
            rubric = score_rubric(
                learning=learning,
                segment=segment,
                quote_present=quote is not None,
                has_timestamp=segment.start_seconds is not None,
            )
            total_score = _profile_rank(rubric.total, rubric.dimensions, profile, config)
            low_confidence = quote is None and segment.start_seconds is None
            speaker = segment.speaker if speaker_is_confident(segment.speaker) else None
            candidates.append(
                CandidateCard(
                    learning=learning,
                    why_principle=why_principle,
                    why_context=why_context,
                    quote=quote,
                    timestamp_start=segment.start_seconds,
                    timestamp_end=segment.end_seconds,
                    location_in_episode=location,
                    speaker=speaker,
                    dimension_scores=rubric.dimensions,
                    total_score=total_score,
                    low_confidence=low_confidence,
                )
            )

    deduped: list[CandidateCard] = []
    seen: list[str] = []
    for card in sorted(candidates, key=lambda c: c.total_score, reverse=True):
        if _is_duplicate(card.learning, seen):
            continue
        seen.append(_normalize_for_dedupe(card.learning))
        deduped.append(card)

    kept: list[CandidateCard] = []
    dropped_low_signal = 0
    for card in deduped:
        raw_total = sum(card.dimension_scores.values())
        if raw_total >= config.threshold_rubric_pass:
            kept.append(card)
        else:
            dropped_low_signal += 1

    draft_cards = kept[:upper_target]

    if verbosity == "concise":
        final_cards = draft_cards[: max(lower_target, min(len(draft_cards), upper_target - 2))]
    elif verbosity == "deep":
        final_cards = draft_cards[:upper_target]
    else:
        final_cards = draft_cards[:upper_target]

    low_conf_count = sum(1 for card in final_cards if card.low_confidence)
    coverage = timestamp_coverage(segments)

    report = ExtractionReport(
        metadata=metadata,
        profile=profile,
        verbosity=verbosity,
        rubric_version=config.rubric_version,
        low_extractable_signal=len(final_cards) < config.minimum_cards,
        cards=final_cards,
        diagnostics=Diagnostics(
            timestamp_coverage=coverage,
            parse_quality=parse_quality_label(coverage),
            cards_kept=len(final_cards),
            cards_dropped_low_signal=dropped_low_signal,
            low_confidence_count=low_conf_count,
            ad_drop_count=0,
            model_calls_used=model_calls_used,
            model_call_cap=config.max_model_calls,
            partial_output=partial_output,
        ),
    )
    return PipelineResult(report=report, draft_cards=draft_cards)
