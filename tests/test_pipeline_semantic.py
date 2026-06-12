from __future__ import annotations

from pathlib import Path

from podlearn.config import load_config
from podlearn.pipeline import run_pipeline
from podlearn.transcript import infer_metadata, remove_ads, segment_transcript

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "transcripts"

PROFILE_FIXTURES = {
    "general": ["general_1.txt", "general_2.txt"],
    "founder_operator": ["founder_1.txt", "founder_2.txt"],
    "product": ["product_1.txt", "product_2.txt"],
    "investing": ["investing_1.txt", "investing_2.txt"],
}


def _load_fixture(name: str) -> str:
    return (FIXTURE_DIR / name).read_text(encoding="utf-8")


def test_semantic_golden_profiles() -> None:
    runtime = load_config(Path("config.yaml"))

    for profile, files in PROFILE_FIXTURES.items():
        for file_name in files:
            raw = _load_fixture(file_name)
            cleaned, ad_count = remove_ads(raw)
            segments = segment_transcript(cleaned)
            metadata = infer_metadata(cleaned)
            result = run_pipeline(
                metadata=metadata,
                segments=segments,
                config=runtime,
                profile=profile,
                verbosity=runtime.verbosity,
            )
            report = result.report
            assert report.diagnostics is not None
            report.diagnostics.ad_drop_count = ad_count

            assert len(report.cards) >= 1
            for card in report.cards:
                assert card.learning
                assert card.why_principle
                assert card.why_context
                assert card.location_in_episode in {"early", "mid", "late"}
                assert card.timestamp_start is not None or card.location_in_episode
                if card.quote is not None:
                    assert len(card.quote) <= 240


def test_long_messy_fixture_triggers_partial_cap_behavior() -> None:
    runtime = load_config(Path("config.yaml"))
    raw = _load_fixture("long_messy.txt")
    cleaned, _ = remove_ads(raw)
    segments = segment_transcript(cleaned)
    metadata = infer_metadata(cleaned)

    result = run_pipeline(
        metadata=metadata,
        segments=segments,
        config=runtime,
        profile=runtime.profile,
        verbosity=runtime.verbosity,
    )

    assert result.report.diagnostics is not None
    assert result.report.diagnostics.partial_output is True
    assert result.report.diagnostics.model_calls_used <= runtime.max_model_calls


def test_adversarial_fixture_rejects_generic_candidates() -> None:
    runtime = load_config(Path("config.yaml"))
    raw = _load_fixture("adversarial_fluff.txt")
    cleaned, _ = remove_ads(raw)
    segments = segment_transcript(cleaned)
    metadata = infer_metadata(cleaned)

    result = run_pipeline(
        metadata=metadata,
        segments=segments,
        config=runtime,
        profile=runtime.profile,
        verbosity=runtime.verbosity,
    )

    report = result.report
    assert report.diagnostics is not None
    kept = report.diagnostics.cards_kept
    dropped = report.diagnostics.cards_dropped_low_signal
    total_considered = kept + dropped
    assert total_considered > 0
    assert dropped / total_considered >= 0.70
