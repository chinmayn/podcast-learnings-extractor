from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any, cast

from podlearn.models import DimensionName, ProfileName, RuntimeConfig, VerbosityName

DEFAULT_CONFIG: dict[str, Any] = {
    "profile": "general",
    "verbosity": "standard",
    "rubric_version": "v1",
    "thresholds": {"rubric_pass": 8, "minimum_cards": 3, "max_model_calls": 12},
    "chunking": {"chunk_tokens": 1800, "overlap_pct": 5},
    "profiles": {
        "general": {
            "weights": {
                "novelty": 1.0,
                "specificity": 1.0,
                "practicality": 1.0,
                "expertise_depth": 1.0,
                "evidence_strength": 1.0,
                "memorability": 1.0,
            }
        },
        "founder_operator": {
            "weights": {
                "novelty": 1.0,
                "specificity": 1.0,
                "practicality": 1.25,
                "expertise_depth": 1.25,
                "evidence_strength": 1.0,
                "memorability": 1.0,
            }
        },
        "product": {
            "weights": {
                "novelty": 1.0,
                "specificity": 1.25,
                "practicality": 1.25,
                "expertise_depth": 1.0,
                "evidence_strength": 1.0,
                "memorability": 1.0,
            }
        },
        "investing": {
            "weights": {
                "novelty": 1.25,
                "specificity": 1.25,
                "practicality": 1.0,
                "expertise_depth": 1.25,
                "evidence_strength": 1.0,
                "memorability": 1.0,
            }
        },
        "operator_product": {
            "weights": {
                "novelty": 1.35,
                "specificity": 1.35,
                "practicality": 1.2,
                "expertise_depth": 1.25,
                "evidence_strength": 1.0,
                "memorability": 1.35,
            }
        },
    },
    "target_ranges": {"short": [5, 7], "medium": [8, 12], "long": [12, 15]},
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(cast(dict[str, Any], result[key]), value)
        else:
            result[key] = value
    return result


def _parse_scalar(raw: str) -> Any:
    raw = raw.strip()
    if raw in {"true", "True"}:
        return True
    if raw in {"false", "False"}:
        return False
    if raw.startswith("[") and raw.endswith("]"):
        inner = raw[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(part.strip()) for part in inner.split(",")]
    try:
        if "." in raw:
            return float(raw)
        return int(raw)
    except ValueError:
        return raw.strip('"').strip("'")


def _simple_yaml_load(text: str) -> dict[str, Any]:
    root: dict[str, Any] = {}
    stack: list[tuple[int, dict[str, Any]]] = [(-1, root)]

    for raw_line in text.splitlines():
        if not raw_line.strip() or raw_line.strip().startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        line = raw_line.strip()
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        value = value.strip()

        while stack and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]

        if value == "":
            child: dict[str, Any] = {}
            parent[key] = child
            stack.append((indent, child))
        else:
            parent[key] = _parse_scalar(value)

    return root


def load_config(config_path: Path | None) -> RuntimeConfig:
    merged: dict[str, Any] = deepcopy(DEFAULT_CONFIG)
    if config_path is not None and config_path.exists():
        parsed: dict[str, Any]
        content = config_path.read_text(encoding="utf-8")
        try:
            import yaml  # type: ignore[import-untyped]

            parsed = cast(dict[str, Any], yaml.safe_load(content) or {})
        except Exception:
            parsed = _simple_yaml_load(content)
        merged = _deep_merge(merged, parsed)

    profile_weights: dict[ProfileName, dict[DimensionName, float]] = {}
    profile_names: tuple[ProfileName, ...] = (
        "general",
        "founder_operator",
        "product",
        "investing",
        "operator_product",
    )
    for profile_name in profile_names:
        profile_cfg = cast(dict[str, Any], merged["profiles"][profile_name])
        weights = cast(dict[str, Any], profile_cfg["weights"])
        profile_weights[profile_name] = {
            "novelty": float(weights["novelty"]),
            "specificity": float(weights["specificity"]),
            "practicality": float(weights["practicality"]),
            "expertise_depth": float(weights["expertise_depth"]),
            "evidence_strength": float(weights["evidence_strength"]),
            "memorability": float(weights["memorability"]),
        }

    target_ranges_raw = cast(dict[str, list[int]], merged["target_ranges"])
    target_ranges = {
        key: (int(values[0]), int(values[1])) for key, values in target_ranges_raw.items()
    }

    return RuntimeConfig(
        profile=cast(ProfileName, merged["profile"]),
        verbosity=cast(VerbosityName, merged["verbosity"]),
        rubric_version=str(merged["rubric_version"]),
        threshold_rubric_pass=int(merged["thresholds"]["rubric_pass"]),
        minimum_cards=int(merged["thresholds"]["minimum_cards"]),
        max_model_calls=int(merged["thresholds"]["max_model_calls"]),
        chunk_tokens=int(merged["chunking"]["chunk_tokens"]),
        overlap_pct=int(merged["chunking"]["overlap_pct"]),
        target_ranges=target_ranges,
        profile_weights=profile_weights,
    )


def apply_overrides(
    base: RuntimeConfig,
    profile: ProfileName | None,
    verbosity: VerbosityName | None,
    rubric_version: str | None,
) -> RuntimeConfig:
    return RuntimeConfig(
        profile=profile or base.profile,
        verbosity=verbosity or base.verbosity,
        rubric_version=rubric_version or base.rubric_version,
        threshold_rubric_pass=base.threshold_rubric_pass,
        minimum_cards=base.minimum_cards,
        max_model_calls=base.max_model_calls,
        chunk_tokens=base.chunk_tokens,
        overlap_pct=base.overlap_pct,
        target_ranges=base.target_ranges,
        profile_weights=base.profile_weights,
    )
