from __future__ import annotations

import math
import re
import unicodedata


def estimate_tokens(text: str) -> int:
    words = len(re.findall(r"\S+", text))
    return max(1, math.ceil(words * 1.3))


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    lowered = normalized.lower()
    slug = re.sub(r"[^a-z0-9]+", "-", lowered).strip("-")
    return slug or "untitled"


def normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def clean_quote(text: str, limit: int = 240) -> str:
    cleaned = normalize_whitespace(text).replace('"', "'")
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 3].rstrip() + "..."


def parse_hhmmss(text: str) -> int | None:
    text = text.strip()
    parts = text.split(":")
    if len(parts) not in (2, 3):
        return None
    try:
        ints = [int(p) for p in parts]
    except ValueError:
        return None
    if len(ints) == 2:
        minutes, seconds = ints
        if minutes < 0 or seconds < 0 or seconds > 59:
            return None
        return minutes * 60 + seconds
    hours, minutes, seconds = ints
    if min(hours, minutes, seconds) < 0:
        return None
    if minutes > 59 or seconds > 59:
        return None
    return hours * 3600 + minutes * 60 + seconds


def format_hhmmss(seconds: int) -> str:
    h = seconds // 3600
    m = (seconds % 3600) // 60
    s = seconds % 60
    return f"{h:02d}:{m:02d}:{s:02d}"


def location_from_ratio(index: int, total: int) -> str:
    if total <= 0:
        return "mid"
    ratio = index / total
    if ratio < 0.33:
        return "early"
    if ratio < 0.66:
        return "mid"
    return "late"
