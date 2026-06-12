from __future__ import annotations

from pathlib import Path

from podlearn.models import CandidateCard, ExtractionReport
from podlearn.utils import format_hhmmss


def _render_locator(card: CandidateCard) -> str:
    if card.timestamp_start is not None and card.timestamp_end is not None:
        return f"{format_hhmmss(card.timestamp_start)}-{format_hhmmss(card.timestamp_end)}"
    if card.timestamp_start is not None:
        return format_hhmmss(card.timestamp_start)
    return card.location_in_episode


def _render_card(card: CandidateCard, idx: int) -> str:
    title_prefix = "[Low confidence] " if card.low_confidence else ""
    lines = [f"### {idx}. {title_prefix}{card.learning}"]
    lines.append(f"- Why It Matters: {card.why_principle} {card.why_context}")

    if card.timestamp_start is not None:
        lines.append(f"- Timestamp: {_render_locator(card)}")
    else:
        lines.append(f"- Location In Episode: {card.location_in_episode}")

    if card.speaker:
        lines.append(f"- Speaker: {card.speaker}")

    if card.quote:
        lines.append(f"> {card.quote}")

    return "\n".join(lines)


def _is_v2(report: ExtractionReport) -> bool:
    return report.profile == "operator_product" or report.rubric_version.startswith("v2")


def _render_card_v2(card: CandidateCard, idx: int) -> str:
    title_prefix = "[Low confidence] " if card.low_confidence else ""
    lines = [f"### {idx}. {title_prefix}{card.learning}", ""]
    body = f"{card.why_principle} {card.why_context}".strip()
    if body:
        lines.append(body)
        lines.append("")

    if card.timestamp_start is not None:
        lines.append(f"- Timestamp: {_render_locator(card)}")
    else:
        lines.append(f"- Location In Episode: {card.location_in_episode}")

    if card.speaker:
        lines.append(f"- Speaker: {card.speaker}")

    if card.quote:
        lines.append("")
        lines.append(f"> {card.quote}")

    return "\n".join(lines)


def render_markdown(report: ExtractionReport) -> str:
    md: list[str] = []
    md.append(f"# {report.metadata.episode_title}")
    md.append("")
    md.append(f"- Podcast: {report.metadata.podcast_name}")
    if report.metadata.episode_url:
        md.append(f"- Episode URL: {report.metadata.episode_url}")
    if report.metadata.published_date:
        md.append(f"- Published Date: {report.metadata.published_date}")
    md.append(f"- Profile: {report.profile}")
    md.append(f"- Verbosity: {report.verbosity}")
    md.append(f"- Rubric Version: {report.rubric_version}")
    if report.low_extractable_signal:
        md.append("- Signal Flag: low_extractable_signal")

    md.append("")
    md.append("## Best 3 To Remember" if _is_v2(report) else "## Best 3 to Remember")
    md.append("")
    for idx, card in enumerate(report.cards[:3], start=1):
        md.append(f"{idx}. {card.learning}")

    md.append("")
    md.append("## Key Learnings")
    md.append("")

    if not report.cards:
        md.append("No cards passed the strict insight threshold.")
    else:
        for idx, card in enumerate(report.cards, start=1):
            renderer = _render_card_v2 if _is_v2(report) else _render_card
            md.append(renderer(card, idx))
            md.append("")

    if report.diagnostics:
        md.append("")
        md.append("## Diagnostics")
        md.append("")
        md.append(f"- Timestamp Coverage: {report.diagnostics.timestamp_coverage:.0%}")
        md.append(f"- Parse Quality: {report.diagnostics.parse_quality}")
        md.append(f"- Cards Kept: {report.diagnostics.cards_kept}")
        md.append(f"- Cards Dropped (Low Signal): {report.diagnostics.cards_dropped_low_signal}")
        md.append(f"- Low-Confidence Cards: {report.diagnostics.low_confidence_count}")
        md.append(f"- Ad Segments Dropped: {report.diagnostics.ad_drop_count}")
        md.append(
            f"- Model Calls Used: {report.diagnostics.model_calls_used}/{report.diagnostics.model_call_cap}"
        )
        if report.diagnostics.partial_output:
            md.append("- Warning: Partial output due to model call cap")

    return "\n".join(md).strip() + "\n"


def write_markdown(path: Path, content: str, overwrite: bool) -> None:
    if path.exists() and not overwrite:
        raise FileExistsError(f"Output already exists: {path}. Use --overwrite to replace it.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
