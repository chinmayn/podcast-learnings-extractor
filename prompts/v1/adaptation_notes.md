# Adaptation Notes (v1)

## Codex

- Keep extraction in a single session for v1 simplicity.
- Confirm model intent before extraction.
- Use the unified template and fill placeholders from config/runtime.

## Claude Code

- Use the same unified template.
- Keep output deterministic by preserving schema fields in the same order.

## Cursor

- Run extraction from terminal command or prompt-runner with identical template parameters.
- Keep profile/verbosity/rubric version sourced from config unless user overrides.
