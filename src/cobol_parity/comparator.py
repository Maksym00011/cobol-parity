"""Field-by-field differential output comparator."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from cobol_parity.contract import CompareRule, FieldSpec, PicKind, RecordSpec


@dataclass(frozen=True)
class FieldDiff:
    """Mismatch on a single output field."""

    field_name: str
    expected: Any
    actual: Any
    reason: str


@dataclass(frozen=True)
class CaseDiff:
    """Mismatch on a single test case across one or more fields."""

    case_index: int
    input_data: dict[str, Any]
    expected_output: dict[str, Any]
    actual_output: dict[str, Any]
    field_diffs: list[FieldDiff]


def _compare_field(
    field: FieldSpec,
    expected: Any,
    actual: Any,
    rules: CompareRule,
) -> FieldDiff | None:
    if field.kind == PicKind.ALPHANUMERIC:
        exp_str = str(expected)
        act_str = str(actual)
        if rules.trim_strings:
            exp_cmp = exp_str.rstrip()
            act_cmp = act_str.rstrip()
        else:
            exp_cmp = exp_str
            act_cmp = act_str
        if exp_cmp != act_cmp:
            return FieldDiff(
                field_name=field.name,
                expected=exp_str,
                actual=act_str,
                reason=f"string mismatch ({exp_cmp!r} != {act_cmp!r})",
            )
        return None

    exp_dec = expected if isinstance(expected, Decimal) else Decimal(str(expected))
    act_dec = actual if isinstance(actual, Decimal) else Decimal(str(actual))
    delta = abs(exp_dec - act_dec)
    if delta > rules.decimal_tolerance:
        return FieldDiff(
            field_name=field.name,
            expected=exp_dec,
            actual=act_dec,
            reason=f"numeric delta {delta} exceeds tolerance {rules.decimal_tolerance}",
        )
    return None


def compare_outputs(
    spec: RecordSpec,
    expected: dict[str, Any],
    actual: dict[str, Any],
    rules: CompareRule,
) -> list[FieldDiff]:
    """Compare legacy and candidate output records field by field."""
    ignored = {name.upper() for name in rules.ignore_fields}
    diffs: list[FieldDiff] = []
    for field in spec.data_fields:
        if field.name.upper() in ignored:
            continue
        if field.name not in expected:
            diffs.append(
                FieldDiff(
                    field_name=field.name,
                    expected=None,
                    actual=actual.get(field.name),
                    reason="missing field in expected output",
                )
            )
            continue
        if field.name not in actual:
            diffs.append(
                FieldDiff(
                    field_name=field.name,
                    expected=expected[field.name],
                    actual=None,
                    reason="missing field in actual output",
                )
            )
            continue
        diff = _compare_field(field, expected[field.name], actual[field.name], rules)
        if diff is not None:
            diffs.append(diff)
    return diffs
