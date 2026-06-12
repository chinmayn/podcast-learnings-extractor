# podlearn

`podlearn` extracts high-signal insights from podcast transcripts in an agent-first workflow.

## What v1 does

- Accepts transcript input from local `.txt`/`.md` file, piped stdin, or direct text argument.
- Asks for explicit model-intent confirmation before running extraction.
- Chunks long transcripts (1800 token target, 5% overlap), extracts candidates, dedupes, ranks, and gates by rubric.
- Produces one markdown note at `notes/<podcast>/<episode>.md`.
- Includes diagnostics in final markdown.

## Installation

```bash
PYTHONPATH=src python3 -m podlearn init --use-pip
source .venv/bin/activate
```

Or, if you already have `uv`:

```bash
podlearn init
```

If you want to install this repo as a Codex skill:

```bash
./scripts/install_skill.sh
```

## Usage

```bash
podlearn extract --input-file ./transcript.txt
```

or

```bash
cat transcript.txt | podlearn extract
```

or

```bash
podlearn extract "<pasted transcript text>"
```

High-taste operator pass:

```bash
podlearn extract --input-file ./transcript.txt --profile operator_product --verbosity deep --rubric-version v2
```

The `operator_product` profile is a draft evidence pass. For gold-style output, run a curator pass that rewrites the draft into 10-12 short-titled cards with concrete episode evidence and a transferable operating principle.

Bootstrap only (no extraction):

```bash
podlearn init
```

## Important flags

- `--non-interactive`: single-pass finalize mode.
- `--dry-run`: parse + infer + preflight only (no extraction calls).
- `--model-intent yes|no`: required in non-interactive mode.
- `--skip-metadata-confirm`: disable metadata confirmation prompt.
- `--overwrite`: overwrite existing output file.
- `--profile`: `general|founder_operator|product|investing|operator_product`.
- `--verbosity`: `concise|standard|deep`.

## Prompt assets

See:

- `prompts/v1/unified_template.md`
- `prompts/v1/adaptation_notes.md`
- `prompts/v2/high_taste_template.md`

## CI expectations

- Required PR checks: lint, type-check, unit tests, semantic golden tests.
- Manual LLM judge workflow stores score reports as artifacts.

## Troubleshooting

- If you see `zsh: no matches found: .[dev]`, quote the extras: `'.[dev]'`.
- PATH warnings for `pytest` or `pygmentize` are not fatal when using `.venv`.
- If your system Python blocks installs, use the bootstrap command above to install into `.venv`.
