"""Batched delta-minimizer (input shrinker) for differential counterexamples."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from cobol_parity.comparator import FieldDiff, compare_outputs
from cobol_parity.contract import FieldSpec, ModuleContract, PicKind, RecordSpec
from cobol_parity.runner import Runner


@dataclass(frozen=True)
class ShrunkCounterexample:
    """Minimal reproducing input discovered by shrinking a failing case."""

    original_input: dict[str, Any]
    minimal_input: dict[str, Any]
    shrink_steps: int
    expected_output: dict[str, Any]
    actual_output: dict[str, Any]
    field_diffs: list[FieldDiff]


def _input_complexity(inp: dict[str, Any], spec: RecordSpec) -> tuple[int, Decimal]:
    non_trivial = 0
    magnitude = Decimal("0")
    for f in spec.data_fields:
        val = inp.get(f.name)
        if f.kind == PicKind.ALPHANUMERIC:
            text = str(val or "").rstrip()
            if text:
                non_trivial += 1
                magnitude += Decimal(len(text))
        else:
            dec = abs(val if isinstance(val, Decimal) else Decimal(str(val)))
            if dec != 0:
                non_trivial += 1
                magnitude += dec
    return non_trivial, magnitude


def _field_candidates(field: FieldSpec, current: Any) -> list[Any]:
    if field.kind == PicKind.ALPHANUMERIC:
        text = str(current or "")
        trimmed = text.rstrip()
        cands: list[str] = []
        if text != "":
            cands.append("")
        if trimmed and trimmed != text:
            cands.append(trimmed)
        if len(trimmed) > 1:
            cands.append(trimmed[:1])
            cands.append(trimmed[:-1])
        return [c for c in cands if c != text]

    dec = current if isinstance(current, Decimal) else Decimal(str(current))
    scale = Decimal(10) ** (-field.frac_digits)
    raw_cands: list[Decimal] = [Decimal("0"), Decimal("1"), Decimal("0.01"), Decimal("0.05")]
    if field.signed:
        raw_cands.extend([Decimal("-1"), Decimal("-0.01"), abs(dec)])
    if dec != 0:
        raw_cands.append((dec / Decimal("2")).quantize(scale))
        raw_cands.append((dec / Decimal("10")).quantize(scale))
        raw_cands.append((dec - scale).quantize(scale))

    valid: list[Decimal] = []
    seen: set[Decimal] = set()
    for cand in raw_cands:
        q = cand.quantize(scale)
        if field.min_value is not None and q < field.min_value:
            continue
        if field.max_value is not None and q > field.max_value:
            continue
        if abs(q) >= abs(dec) and q != -dec:
            if q == dec:
                continue
            if abs(q) > abs(dec):
                continue
        if q != dec and q not in seen:
            seen.add(q)
            valid.append(q)
    return valid


class InputShrinker:
    """Minimizes failing inputs using batched differential evaluation."""

    def __init__(self, legacy_runner: Runner, candidate_runner: Runner) -> None:
        self.legacy_runner = legacy_runner
        self.candidate_runner = candidate_runner

    def shrink(
        self,
        contract: ModuleContract,
        failing_input: dict[str, Any],
        target_fields: set[str] | None = None,
        max_rounds: int = 30,
    ) -> ShrunkCounterexample:
        """Reduce a failing input to the simplest input still triggering a mismatch."""
        base_exp = self.legacy_runner.run_batch(contract, [failing_input])[0]
        base_act = self.candidate_runner.run_batch(contract, [failing_input])[0]
        base_diffs = compare_outputs(
            contract.output_record, base_exp, base_act, contract.compare_rules
        )
        if not base_diffs:
            raise ValueError("Provided input does not fail differential check")

        current = dict(failing_input)
        cur_exp = base_exp
        cur_act = base_act
        cur_diffs = base_diffs
        cur_score = _input_complexity(current, contract.input_record)
        steps = 0

        fields = contract.input_record.data_fields
        for _ in range(max_rounds):
            candidates: list[dict[str, Any]] = []
            for field in fields:
                for val in _field_candidates(field, current[field.name]):
                    cand = dict(current)
                    cand[field.name] = val
                    if _input_complexity(cand, contract.input_record) < cur_score:
                        candidates.append(cand)

            if not candidates:
                break

            exp_batch = self.legacy_runner.run_batch(contract, candidates)
            act_batch = self.candidate_runner.run_batch(contract, candidates)

            best_idx: int | None = None
            best_score = cur_score
            best_diffs: list[FieldDiff] = []

            for idx, (cand, exp_out, act_out) in enumerate(
                zip(candidates, exp_batch, act_batch, strict=True)
            ):
                diffs = compare_outputs(
                    contract.output_record, exp_out, act_out, contract.compare_rules
                )
                if not diffs:
                    continue
                if target_fields and not ({d.field_name for d in diffs} & target_fields):
                    continue
                score = _input_complexity(cand, contract.input_record)
                if score < best_score:
                    best_score = score
                    best_idx = idx
                    best_diffs = diffs

            if best_idx is None:
                break

            current = candidates[best_idx]
            cur_exp = exp_batch[best_idx]
            cur_act = act_batch[best_idx]
            cur_diffs = best_diffs
            cur_score = best_score
            steps += 1

        return ShrunkCounterexample(
            original_input=dict(failing_input),
            minimal_input=current,
            shrink_steps=steps,
            expected_output=cur_exp,
            actual_output=cur_act,
            field_diffs=cur_diffs,
        )
