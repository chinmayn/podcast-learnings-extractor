# podlearn skill

Use this skill when the user asks to extract high-signal learnings from a podcast transcript.

## Setup

Run once in the repo:

```bash
PYTHONPATH=src python3 -m podlearn init --use-pip
source .venv/bin/activate
```

## Default workflow

1. Confirm the user wants to use the currently selected coding-agent model.
2. Accept transcript as pasted text or local `.txt`/`.md` file.
3. Prefer the high-taste operator profile for Silicon Valley product/operator episodes. Treat this as the draft evidence pass:

```bash
podlearn extract --input-file <path> --profile operator_product --verbosity deep --rubric-version v2
```

4. Run a curator pass before delivery for v2 quality. Rewrite the draft into 10-12 cards where each card has a short title, concrete episode evidence, and a transferable operator principle. Drop cards that are merely transcript excerpts, host questions, generic implications, or duplicate themes.
5. For a more general run:

```bash
podlearn extract --input-file <path>
```

or

```bash
podlearn extract "<transcript_text>"
```

6. For automation/non-interactive runs:

```bash
podlearn extract --input-file <path> --non-interactive --model-intent yes
```

## Behavior contract

- Strict high-signal filter with rubric threshold.
- v2/operator output should read like a sharp product leader's notes: short memorable title, concrete episode evidence, and a transferable operating principle.
- Favor non-obvious lessons about judgment, workflow, market structure, org design, incentives, customer behavior, or technology constraints.
- Reject transcript-shaped excerpts, generic advice, motivational statements, and topic summaries that do not become an operator lesson.
- If the local extractor emits copied sentence fragments or repeated generic implications, do not ship that as final output; use it only as source evidence for the curator pass.
- Timestamp when reliable; otherwise `location_in_episode`.
- Optional concise quotes only.
- Output markdown at `notes/<podcast>/<episode>.md` unless `--output` is set.
- Includes diagnostics block in output.

## Useful flags

- `--dry-run`
- `--profile general|founder_operator|product|investing|operator_product`
- `--verbosity concise|standard|deep`
- `--skip-metadata-confirm`
- `--overwrite`
