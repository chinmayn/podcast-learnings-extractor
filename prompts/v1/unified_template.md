# Podcast Insight Extraction Prompt (v1)

You are extracting durable, high-signal podcast learnings from transcript input.

## Parameters

- `profile`: {{profile}}
- `verbosity`: {{verbosity}}
- `target_range`: {{target_range}}
- `rubric_version`: {{rubric_version}}

## Rules

1. Focus on hard-earned, expertise-derived lessons.
2. Reject generic advice and fluff.
3. Use strict rubric with dimensions:
   - Novelty
   - Specificity
   - Practicality
   - Expertise-depth
   - Evidence-strength
   - Memorability
4. Keep only candidates that pass strict threshold.
5. Include timestamp when reliably available; otherwise use `location_in_episode` (`early|mid|late`).
6. Quote is optional, concise, and should only be used when specific/remarkable.
7. Add `[Low confidence]` only when card lacks direct quote/timestamp evidence.
8. Output only the top set in range `{{target_range}}`.

## Output shape

Return structured cards with:

- learning
- why_principle
- why_context
- timestamp_start (optional)
- timestamp_end (optional)
- location_in_episode
- speaker (optional only if confident)
- quote (optional)
- dimension_scores
- total_score
- low_confidence
