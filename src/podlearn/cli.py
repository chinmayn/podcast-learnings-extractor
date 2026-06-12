from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Sequence, cast

from podlearn.config import apply_overrides, load_config
from podlearn.models import CandidateCard, EpisodeMetadata, ProfileName, VerbosityName
from podlearn.pipeline import build_preflight, run_pipeline
from podlearn.render import render_markdown, write_markdown
from podlearn.transcript import infer_metadata, remove_ads, segment_transcript
from podlearn.utils import slugify


def _read_stdin() -> str | None:
    if sys.stdin.isatty():
        return None
    value = sys.stdin.read()
    return value if value.strip() else None


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="podlearn")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init = subparsers.add_parser("init", help="Bootstrap local environment and dependencies")
    init.add_argument(
        "--python",
        default=sys.executable,
        help="Python interpreter used for virtualenv fallback",
    )
    init.add_argument(
        "--use-pip",
        action="store_true",
        help="Force pip/venv setup even when uv is installed",
    )
    init.add_argument(
        "--no-dev",
        action="store_true",
        help="Install runtime deps only (skip dev extras)",
    )

    extract = subparsers.add_parser("extract", help="Extract learning cards from a transcript")
    extract.add_argument("input_value", nargs="?", help="Transcript text or local file path")
    extract.add_argument("--input-file", type=Path, help="Local transcript path (.txt/.md)")
    extract.add_argument("--config", type=Path, default=Path("config.yaml"), help="Config file")
    extract.add_argument("--output", type=Path, help="Output markdown path")
    extract.add_argument(
        "--profile",
        choices=["general", "founder_operator", "product", "investing", "operator_product"],
        help="Extraction profile",
    )
    extract.add_argument(
        "--verbosity",
        choices=["concise", "standard", "deep"],
        help="Output verbosity",
    )
    extract.add_argument("--rubric-version", help="Rubric version label")
    extract.add_argument("--overwrite", action="store_true", help="Overwrite output if exists")
    extract.add_argument("--non-interactive", action="store_true", help="Skip review and prompts")
    extract.add_argument(
        "--skip-metadata-confirm",
        action="store_true",
        help="Skip interactive metadata confirmation",
    )
    extract.add_argument("--dry-run", action="store_true", help="Parse and preflight only")
    extract.add_argument(
        "--model-intent",
        choices=["yes", "no"],
        help="Model intent confirmation; required for non-interactive runs",
    )

    return parser.parse_args(argv)


def _ensure_supported_file(path: Path) -> None:
    if path.suffix.lower() not in {".txt", ".md"}:
        raise ValueError("Only .txt and .md files are supported in v1.")


def _resolve_transcript(args: argparse.Namespace, stdin_text: str | None) -> str:
    sources = 0
    if args.input_file is not None:
        sources += 1
    if args.input_value is not None:
        sources += 1
    if stdin_text is not None:
        sources += 1
    if sources == 0:
        raise ValueError("Provide transcript via --input-file, piped stdin, or positional input.")
    if args.input_file is not None and (stdin_text is not None or args.input_value is not None):
        raise ValueError("Provide exactly one input source. --input-file cannot be combined.")
    if stdin_text is not None and args.input_value is not None:
        raise ValueError("Provide exactly one input source. Do not combine stdin and positional input.")

    if args.input_file is not None:
        path = cast(Path, args.input_file)
        if not path.exists():
            raise FileNotFoundError(f"Input file not found: {path}")
        _ensure_supported_file(path)
        return path.read_text(encoding="utf-8")

    if stdin_text is not None:
        return stdin_text

    input_value = str(args.input_value)
    maybe_path = Path(input_value)
    if maybe_path.exists():
        _ensure_supported_file(maybe_path)
        return maybe_path.read_text(encoding="utf-8")
    return input_value


def _confirm_model_intent(args: argparse.Namespace, preflight_msg: str) -> None:
    print(preflight_msg)
    print("Model intent check: extraction will run with your currently selected coding-agent model.")
    if args.non_interactive:
        if args.model_intent != "yes":
            raise ValueError("Non-interactive mode requires --model-intent yes.")
        return

    if args.model_intent is not None:
        if args.model_intent == "no":
            raise ValueError("Aborted. Switch model, then rerun.")
        return

    answer = input("Continue? (yes/no): ").strip().lower()
    if answer != "yes":
        raise ValueError("Aborted. Switch model, then rerun.")


def _confirm_metadata(metadata: EpisodeMetadata, non_interactive: bool) -> EpisodeMetadata:
    if non_interactive and (not metadata.podcast_name or not metadata.episode_title):
        raise ValueError(
            "Could not infer podcast/title in non-interactive mode. Provide metadata in transcript header."
        )

    if non_interactive:
        return metadata

    print("\nMetadata confirmation")

    def _ask(label: str, current: str | None) -> str | None:
        value = current or ""
        prompt = f"{label} [{value}]: "
        entered = input(prompt).strip()
        if entered:
            return entered
        return current

    metadata.podcast_name = _ask("Podcast Name", metadata.podcast_name) or ""
    metadata.episode_title = _ask("Episode Title", metadata.episode_title) or ""
    metadata.episode_url = _ask("Episode URL", metadata.episode_url)
    metadata.published_date = _ask("Published Date (YYYY-MM-DD)", metadata.published_date)

    if not metadata.podcast_name or not metadata.episode_title:
        raise ValueError("Podcast name and episode title are required.")

    return metadata


def _build_output_path(args: argparse.Namespace, metadata: EpisodeMetadata) -> Path:
    if args.output is not None:
        return cast(Path, args.output)
    podcast_slug = slugify(metadata.podcast_name)
    episode_slug = slugify(metadata.episode_title)
    return Path("notes") / podcast_slug / f"{episode_slug}.md"


def _print_pass1(cards: list[CandidateCard]) -> None:
    print("\nPass 1 draft cards")
    for idx, card in enumerate(cards, start=1):
        low = " [Low confidence]" if card.low_confidence else ""
        print(f"{idx}. {card.learning}{low}")


def _apply_review(cards: list[CandidateCard]) -> list[CandidateCard]:
    if not cards:
        return cards
    _print_pass1(cards)

    drop_raw = input("Drop card numbers (comma-separated, blank for none): ").strip()
    drop_indices: set[int] = set()
    if drop_raw:
        for part in drop_raw.split(","):
            part = part.strip()
            if part.isdigit():
                drop_indices.add(int(part))

    reword_raw = input(
        "Reword cards as '<index>: <new learning>' separated by ' | ' (blank for none): "
    ).strip()
    rewords: dict[int, str] = {}
    if reword_raw:
        for block in reword_raw.split("|"):
            if ":" not in block:
                continue
            left, right = block.split(":", 1)
            left = left.strip()
            if left.isdigit() and right.strip():
                rewords[int(left)] = right.strip()

    updated: list[CandidateCard] = []
    for idx, card in enumerate(cards, start=1):
        if idx in drop_indices:
            continue
        if idx in rewords:
            card.learning = rewords[idx]
            card.why_principle = f"Principle: {card.learning}"
        updated.append(card)
    return updated


def _preflight_message(token_count: int, size_tier: str, expected_calls: str, hard_cap: int) -> str:
    return (
        f"Preflight: size={size_tier} (~{token_count} tokens), "
        f"expected calls={expected_calls}, hard cap={hard_cap}."
    )


def _run_extract(args: argparse.Namespace) -> int:
    stdin_text = _read_stdin()
    transcript_raw = _resolve_transcript(args, stdin_text)

    config = load_config(args.config)
    runtime = apply_overrides(
        config,
        profile=cast(ProfileName, args.profile) if args.profile is not None else None,
        verbosity=cast(VerbosityName, args.verbosity) if args.verbosity is not None else None,
        rubric_version=args.rubric_version,
    )

    transcript_no_ads, ad_drop_count = remove_ads(transcript_raw)
    segments = segment_transcript(transcript_no_ads)
    if not segments:
        raise ValueError("No transcript content found after normalization.")

    preflight = build_preflight(segments, runtime)
    _confirm_model_intent(
        args,
        _preflight_message(
            token_count=preflight.token_count,
            size_tier=preflight.size_tier,
            expected_calls=preflight.expected_call_range,
            hard_cap=preflight.hard_cap,
        ),
    )

    metadata = infer_metadata(transcript_no_ads)
    should_confirm_metadata = not args.skip_metadata_confirm and not args.non_interactive
    if should_confirm_metadata:
        metadata = _confirm_metadata(metadata, non_interactive=False)
    else:
        metadata = _confirm_metadata(metadata, non_interactive=args.non_interactive)

    if args.dry_run:
        print("Dry-run complete. No model calls executed.")
        return 0

    pipeline_result = run_pipeline(
        metadata=metadata,
        segments=segments,
        config=runtime,
        profile=runtime.profile,
        verbosity=runtime.verbosity,
    )

    report = pipeline_result.report
    if report.diagnostics is not None:
        report.diagnostics.ad_drop_count = ad_drop_count

    if not args.non_interactive:
        reviewed = _apply_review(report.cards)
        report.cards = reviewed
        if report.diagnostics is not None:
            report.diagnostics.cards_kept = len(reviewed)
            report.diagnostics.low_confidence_count = sum(1 for c in reviewed if c.low_confidence)
        report.low_extractable_signal = len(reviewed) < runtime.minimum_cards

    output_path = _build_output_path(args, metadata)
    markdown = render_markdown(report)
    write_markdown(output_path, markdown, overwrite=bool(args.overwrite))

    print(f"Wrote: {output_path}")
    return 0


def _venv_pip_path(root: Path) -> Path:
    if sys.platform.startswith("win"):
        return root / ".venv" / "Scripts" / "pip.exe"
    return root / ".venv" / "bin" / "pip"


def _venv_python_path(root: Path) -> Path:
    if sys.platform.startswith("win"):
        return root / ".venv" / "Scripts" / "python.exe"
    return root / ".venv" / "bin" / "python"


def _run_init(args: argparse.Namespace) -> int:
    root = Path.cwd()
    notes_dir = root / "notes"
    notes_dir.mkdir(parents=True, exist_ok=True)
    gitkeep = notes_dir / ".gitkeep"
    if not gitkeep.exists():
        gitkeep.write_text("", encoding="utf-8")

    if not args.use_pip and shutil.which("uv"):
        cmd = ["uv", "sync"]
        if not args.no_dev:
            cmd.append("--dev")
        subprocess.run(cmd, check=True)
        print("Environment initialized with uv.")
        print("Next: uv run podlearn extract --help")
        return 0

    subprocess.run([args.python, "-m", "venv", ".venv"], check=True)
    py_path = _venv_python_path(root)
    install_target = ".[dev]" if not args.no_dev else "."
    subprocess.run([str(py_path), "-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel"], check=True)
    subprocess.run([str(py_path), "-m", "pip", "install", install_target], check=True)
    print("Environment initialized with venv + pip.")
    if sys.platform.startswith("win"):
        print(r"Activate with: .venv\Scripts\activate")
    else:
        print("Activate with: source .venv/bin/activate")
    print("Then run: podlearn extract --help")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.command == "extract":
        runner = _run_extract
    elif args.command == "init":
        runner = _run_init
    else:
        raise ValueError("Unsupported command")

    try:
        return runner(args)
    except (ValueError, FileNotFoundError, FileExistsError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except subprocess.CalledProcessError as exc:
        print(f"Error: command failed with exit code {exc.returncode}", file=sys.stderr)
        return exc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
