from __future__ import annotations

from podlearn.transcript import infer_metadata, remove_ads, segment_transcript, timestamp_coverage


def test_segment_transcript_parses_timestamp_and_speaker() -> None:
    raw = "00:01:02 Jane Doe: We learned this the hard way."
    segments = segment_transcript(raw)
    assert len(segments) == 1
    seg = segments[0]
    assert seg.start_seconds == 62
    assert seg.speaker == "Jane Doe"
    assert "hard way" in seg.text


def test_remove_ads_drops_promotional_lines() -> None:
    raw = "Line one\nThis episode is sponsored by Brand\nLine three"
    cleaned, dropped = remove_ads(raw)
    assert dropped == 1
    assert "sponsored" not in cleaned.lower()


def test_infer_metadata_from_headers() -> None:
    raw = "Podcast: Sample Show\nEpisode: Deep Lessons\nPublished: 2026-03-01\n"
    metadata = infer_metadata(raw)
    assert metadata.podcast_name == "Sample Show"
    assert metadata.episode_title == "Deep Lessons"
    assert metadata.published_date == "2026-03-01"


def test_timestamp_coverage() -> None:
    raw = "00:00:01 Host: A\nNo timestamp here\n00:00:10 Host: B"
    segments = segment_transcript(raw)
    coverage = timestamp_coverage(segments)
    assert 0.6 <= coverage <= 0.7
