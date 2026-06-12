from __future__ import annotations

import re
from typing import Iterable

from podlearn.models import EpisodeMetadata, TranscriptSegment
from podlearn.utils import normalize_whitespace, parse_hhmmss

TIMESTAMP_PATTERN = re.compile(
    r"(?P<start>\b\d{1,2}:\d{2}(?::\d{2})?\b)(?:\s*[-–]\s*(?P<end>\b\d{1,2}:\d{2}(?::\d{2})?\b))?"
)
SPEAKER_PATTERN = re.compile(r"^(?P<speaker>[A-Za-z][A-Za-z0-9_\- ]{1,40}?):\s*(?P<body>.+)$")
AD_KEYWORDS = (
    "sponsor",
    "sponsored",
    "brought to you by",
    "promo code",
    "use code",
    "this episode is sponsored",
    "advertisement",
)
METADATA_PREFIXES = ("podcast:", "show:", "episode:", "title:", "url:", "published:")
NOISE_EXACT = {"colossus, llc."}
SECTION_WORD_LIMIT = 12


def remove_ads(text: str) -> tuple[str, int]:
    kept: list[str] = []
    dropped = 0
    for raw_line in text.splitlines():
        lowered = raw_line.lower()
        if any(keyword in lowered for keyword in AD_KEYWORDS):
            dropped += 1
            continue
        kept.append(raw_line)
    return "\n".join(kept), dropped


def _extract_timestamp(line: str) -> tuple[int | None, int | None, str]:
    match = TIMESTAMP_PATTERN.search(line)
    if not match:
        return None, None, line
    start = parse_hhmmss(match.group("start"))
    end = parse_hhmmss(match.group("end")) if match.group("end") else None
    cleaned = (line[: match.start()] + line[match.end() :]).strip(" -[]()")
    return start, end, cleaned


def _extract_speaker(line: str) -> tuple[str | None, str]:
    match = SPEAKER_PATTERN.match(line.strip())
    if not match:
        return None, line
    return normalize_whitespace(match.group("speaker")), normalize_whitespace(match.group("body"))


def _is_noise_line(line: str) -> bool:
    lowered = line.lower()
    if lowered in NOISE_EXACT:
        return True
    if lowered.startswith("--- page ") and lowered.endswith("---"):
        return True
    if "© copyright" in lowered or lowered.startswith("page ") and " of " in lowered:
        return True
    return False


def _is_metadata_line(line: str) -> bool:
    return line.lower().startswith(METADATA_PREFIXES)


def _titlecase_ratio(words: list[str]) -> float:
    if not words:
        return 0.0
    titleish = 0
    for word in words:
        stripped = word.strip("'\"()[]")
        if not stripped:
            continue
        if stripped.isupper() or stripped[0].isupper() or stripped.lower() in {"and", "or", "of", "the", "a", "an", "to", "for", "in", "on"}:
            titleish += 1
    return titleish / len(words)


def _looks_like_heading(line: str) -> bool:
    if _is_metadata_line(line) or _is_noise_line(line):
        return False
    if TIMESTAMP_PATTERN.search(line) or SPEAKER_PATTERN.match(line):
        return False
    if line.endswith((".", "?", "!", ",")):
        return False
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9'&-]*", line)
    if len(words) < 2 or len(words) > SECTION_WORD_LIMIT or len(line) > 90:
        return False
    return _titlecase_ratio(words) >= 0.65


def _looks_like_speaker_marker(line: str) -> bool:
    if TIMESTAMP_PATTERN.search(line) or SPEAKER_PATTERN.match(line):
        return False
    if line.endswith((".", "?", "!", ",")):
        return False
    words = re.findall(r"[A-Za-z][A-Za-z'-]*", line)
    if not 1 <= len(words) <= 3:
        return False
    if len(words) == 1 and words[0].lower() in {"introduction", "transcript"}:
        return False
    return _titlecase_ratio(words) == 1.0


def _should_join_continuation(previous_raw_len: int, previous_text: str, line: str) -> bool:
    if not previous_text:
        return False
    if line and line[0].islower():
        return True
    if previous_raw_len >= 68 and not previous_text.endswith((".", "?", "!", ":")):
        return True
    if previous_text.endswith(("-", "–", "—")):
        return True
    return False


def segment_transcript(text: str) -> list[TranscriptSegment]:
    segments: list[TranscriptSegment] = []
    index = 0
    current_text: list[str] = []
    current_start: int | None = None
    current_end: int | None = None
    current_speaker: str | None = None
    current_first_index = 0
    current_last_raw_len = 0
    pending_speaker: str | None = None

    def flush_current() -> None:
        nonlocal current_text, current_start, current_end, current_speaker
        nonlocal current_first_index, current_last_raw_len
        if not current_text:
            return
        payload = normalize_whitespace(" ".join(current_text))
        if payload:
            segments.append(
                TranscriptSegment(
                    text=payload,
                    start_seconds=current_start,
                    end_seconds=current_end,
                    speaker=current_speaker,
                    raw_index=current_first_index,
                )
            )
        current_text = []
        current_start = None
        current_end = None
        current_speaker = None
        current_last_raw_len = 0

    for raw_line in text.splitlines():
        line = normalize_whitespace(raw_line)
        if not line:
            flush_current()
            continue
        if _is_noise_line(line) or _is_metadata_line(line):
            continue

        start, end, without_time = _extract_timestamp(line)
        speaker, body = _extract_speaker(without_time)
        payload = normalize_whitespace(body)
        if not payload:
            continue

        if speaker is not None or start is not None:
            flush_current()
            current_text = [payload]
            current_start = start
            current_end = end
            current_speaker = speaker
            current_first_index = index
            current_last_raw_len = len(raw_line)
            pending_speaker = None
            index += 1
            continue

        if _looks_like_heading(payload):
            flush_current()
            segments.append(
                TranscriptSegment(
                    text=payload,
                    start_seconds=None,
                    end_seconds=None,
                    speaker=None,
                    raw_index=index,
                )
            )
            pending_speaker = None
            index += 1
            continue

        if _looks_like_speaker_marker(payload):
            flush_current()
            pending_speaker = payload
            index += 1
            continue

        if current_text and _should_join_continuation(current_last_raw_len, current_text[-1], payload):
            current_text.append(payload)
            current_last_raw_len = len(raw_line)
        else:
            flush_current()
            current_text = [payload]
            current_start = None
            current_end = None
            current_speaker = pending_speaker
            current_first_index = index
            current_last_raw_len = len(raw_line)
            pending_speaker = None
        index += 1
    flush_current()
    return segments


def infer_metadata(text: str) -> EpisodeMetadata:
    podcast_name = ""
    episode_title = ""
    episode_url: str | None = None
    published_date: str | None = None

    lines = [
        normalize_whitespace(line)
        for line in text.splitlines()
        if normalize_whitespace(line) and not _is_noise_line(normalize_whitespace(line))
    ]
    for line in lines[:30]:
        lower = line.lower()
        if lower.startswith("podcast:"):
            podcast_name = line.split(":", 1)[1].strip()
        elif lower.startswith("show:") and not podcast_name:
            podcast_name = line.split(":", 1)[1].strip()
        elif lower.startswith("episode:"):
            episode_title = line.split(":", 1)[1].strip()
        elif lower.startswith("title:") and not episode_title:
            episode_title = line.split(":", 1)[1].strip()
        elif lower.startswith("url:"):
            episode_url = line.split(":", 1)[1].strip() or None
        elif lower.startswith("published:"):
            published_date = line.split(":", 1)[1].strip() or None

    if not podcast_name or not episode_title:
        for line in lines[:80]:
            if " - " not in line or len(line) > 140:
                continue
            left, right = [part.strip() for part in line.split(" - ", 1)]
            if left and right:
                podcast_name = podcast_name or left
                episode_title = episode_title or right
                break

    if not episode_title:
        first_content = next((line for line in lines if not _is_metadata_line(line)), "")
        episode_title = first_content[:120] if first_content else ""
    if not podcast_name:
        podcast_name = ""

    return EpisodeMetadata(
        podcast_name=podcast_name,
        episode_title=episode_title,
        episode_url=episode_url,
        published_date=published_date,
    )


def timestamp_coverage(segments: Iterable[TranscriptSegment]) -> float:
    items = list(segments)
    if not items:
        return 0.0
    with_ts = sum(1 for seg in items if seg.start_seconds is not None)
    return with_ts / len(items)


def parse_quality_label(coverage: float) -> str:
    if coverage >= 0.6:
        return "high"
    if coverage >= 0.3:
        return "medium"
    return "low"


def speaker_is_confident(name: str | None) -> bool:
    if not name:
        return False
    lowered = name.lower()
    if lowered.startswith("speaker") or lowered in {"host", "guest", "interviewer"}:
        return False
    parts = [p for p in name.split(" ") if p]
    return len(parts) >= 2 and all(part[0].isalpha() for part in parts)
