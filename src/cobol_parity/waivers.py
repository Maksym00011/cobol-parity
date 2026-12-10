"""Approved discrepancy waivers for differential verification."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import yaml

from cobol_parity.comparator import FieldDiff


@dataclass(frozen=True)
class WaiverRule:
    """Formal approval for an expected legacy discrepancy."""

    id: str
    field_name: str
    reason: str
    approved_by: str
    max_delta: Decimal | None = None
    input_match: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class WaivedDiff:
    """Audit record of a mismatch suppressed by an approved waiver."""

    case_index: int
    waiver_id: str
    field_diff: FieldDiff


def parse_waiver_list(raw_list: list[dict[str, Any]]) -> list[WaiverRule]:
    """Parse WaiverRule objects from a YAML-decoded list."""
    rules: list[WaiverRule] = []
    for item in raw_list:
        max_delta_raw = item.get("max_delta")
        max_delta = Decimal(str(max_delta_raw)) if max_delta_raw is not None else None
        raw_match = item.get("input_match") or {}
        input_match = {str(k).upper(): str(v).strip() for k, v in raw_match.items()}
        rules.append(
            WaiverRule(
                id=str(item["id"]),
                field_name=str(item["field_name"]).upper(),
                reason=str(item["reason"]),
                approved_by=str(item["approved_by"]),
                max_delta=max_delta,
                input_match=input_match,
            )
        )
    return rules


def load_waivers(path: Path) -> list[WaiverRule]:
    """Load approved WaiverRule definitions from a YAML file."""
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if raw is None:
        return []
    if isinstance(raw, dict):
        items = raw.get("waivers") or []
    elif isinstance(raw, list):
        items = raw
    else:
        raise ValueError(f"Invalid waivers YAML format in {path}")
    return parse_waiver_list(items)


def match_waiver(
    field_diff: FieldDiff,
    input_data: dict[str, Any],
    waivers: list[WaiverRule],
) -> WaiverRule | None:
    """Return the first WaiverRule matching this field diff and input, if any."""
    fname = field_diff.field_name.upper()
    for rule in waivers:
        if rule.field_name not in {"*", fname}:
            continue
        if rule.input_match:
            matched = all(
                str(input_data.get(k, "")).strip() == v
                for k, v in rule.input_match.items()
            )
            if not matched:
                continue
        if rule.max_delta is not None:
            try:
                exp_dec = Decimal(str(field_diff.expected))
                act_dec = Decimal(str(field_diff.actual))
            except (InvalidOperation, ValueError):
                continue
            if abs(exp_dec - act_dec) > rule.max_delta:
                continue
        return rule
    return None
