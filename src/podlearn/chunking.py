from __future__ import annotations

from dataclasses import dataclass

from podlearn.models import TranscriptSegment
from podlearn.utils import estimate_tokens


@dataclass
class SegmentChunk:
    segments: list[TranscriptSegment]
    chunk_index: int



def chunk_segments(
    segments: list[TranscriptSegment],
    chunk_tokens: int,
    overlap_pct: int,
) -> list[SegmentChunk]:
    if not segments:
        return []

    overlap_target = int(chunk_tokens * (overlap_pct / 100.0))
    chunks: list[SegmentChunk] = []
    start_idx = 0
    chunk_index = 0

    while start_idx < len(segments):
        current_tokens = 0
        end_idx = start_idx

        while end_idx < len(segments):
            seg_tokens = estimate_tokens(segments[end_idx].text)
            if current_tokens > 0 and current_tokens + seg_tokens > chunk_tokens:
                break
            current_tokens += seg_tokens
            end_idx += 1

        if end_idx == start_idx:
            end_idx += 1

        chunk_segments_list = segments[start_idx:end_idx]
        chunks.append(SegmentChunk(segments=chunk_segments_list, chunk_index=chunk_index))
        chunk_index += 1

        if end_idx >= len(segments):
            break

        overlap_tokens = 0
        overlap_idx = end_idx
        while overlap_idx > start_idx and overlap_tokens < overlap_target:
            overlap_idx -= 1
            overlap_tokens += estimate_tokens(segments[overlap_idx].text)

        start_idx = max(overlap_idx, start_idx + 1)

    return chunks
