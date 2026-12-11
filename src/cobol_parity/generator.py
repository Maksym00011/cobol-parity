"""Unfitted COBOL-driven input generator using source literal extraction, type boundaries, and seeded randomness."""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from cobol_parity.contract import FieldSpec, ModuleContract, PicKind
from cobol_parity.gotchas import generate_gotcha_values, select_relevant_gotchas

_ALPHA_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 "

_QUOTED_STR_RE = re.compile(r"'([^']*)'|\"([^\"]*)\"")
_NUM_LIT_RE = re.compile(r"(?<![A-Za-z0-9_-])([+-]?\d+(?:\.\d+)?)(?![A-Za-z0-9_-])")
_LEVEL_88_RE = re.compile(
    r"^88\s+([A-Z0-9-]+)\s+VALUES?(?:\s+(?:ARE|IS))?\s+(.*)$",
    re.IGNORECASE,
)
_DATA_VALUE_RE = re.compile(
    r"^(\d{2})\s+([A-Z0-9-]+)\b.*\bVALUE(?:\s+IS)?\s+(.*)$",
    re.IGNORECASE,
)
_EVALUATE_RE = re.compile(r"\bEVALUATE\s+(TRUE|FALSE|[A-Z0-9-]+)\b", re.IGNORECASE)
_WHEN_RE = re.compile(r"\bWHEN\s+(.*)$", re.IGNORECASE)
_CMP_FWD_RE = re.compile(
    r"\b([A-Z][A-Z0-9-]*)\s+(?:IS\s+)?(?:NOT\s+)?"
    r"(?:=|<>|<=|>=|<|>|EQUAL(?:\s+TO)?|LESS(?:\s+THAN)?|GREATER(?:\s+THAN)?)\s+"
    r"('[^']*'|\"[^\"]*\"|[+-]?\d+(?:\.\d+)?)(?=\s|$|\.)",
    re.IGNORECASE,
)
_CMP_REV_RE = re.compile(
    r"('[^']*'|\"[^\"]*\"|[+-]?\d+(?:\.\d+)?)\s+(?:IS\s+)?(?:NOT\s+)?"
    r"(?:=|<>|<=|>=|<|>|EQUAL(?:\s+TO)?|LESS(?:\s+THAN)?|GREATER(?:\s+THAN)?)\s+"
    r"\b([A-Z][A-Z0-9-]*)\b",
    re.IGNORECASE,
)


@dataclass
class ExtractedLiterals:
    """Literals extracted directly from COBOL source and copybooks."""

    per_field_strings: dict[str, list[str]] = field(default_factory=dict)
    per_field_numerics: dict[str, list[Decimal]] = field(default_factory=dict)
    global_strings: list[str] = field(default_factory=list)
    global_numerics: list[Decimal] = field(default_factory=list)


def _normalize_cobol_text(text: str, source_format: str) -> list[str]:
    cleaned: list[str] = []
    for raw_line in text.splitlines():
        if source_format == "fixed":
            if len(raw_line) < 7:
                continue
            if raw_line[6] in ("*", "/", "-"):
                continue
            content = raw_line[7:72]
        else:
            content = raw_line.split("*>", 1)[0]
        stripped = content.strip()
        if stripped:
            cleaned.append(stripped)
    return cleaned


def _split_periods_outside_quotes(text: str) -> list[str]:
    stmts: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    for ch in text:
        if quote is not None:
            buf.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
        elif ch == ".":
            s = "".join(buf).strip()
            if s:
                stmts.append(s)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        stmts.append(tail)
    return stmts


def _extract_strings_and_numbers(fragment: str) -> tuple[list[str], list[Decimal]]:
    strings: list[str] = []
    for m in _QUOTED_STR_RE.finditer(fragment):
        val = m.group(1) if m.group(1) is not None else m.group(2)
        if val not in strings:
            strings.append(val)

    no_quotes = _QUOTED_STR_RE.sub(" ", fragment)
    numerics: list[Decimal] = []
    for m in _NUM_LIT_RE.finditer(no_quotes):
        try:
            d = Decimal(m.group(1))
        except InvalidOperation:
            continue
        if d.is_finite() and d not in numerics:
            numerics.append(d)
    return strings, numerics


def _append_unique(mapping: dict[str, list[Any]], key: str, items: list[Any]) -> None:
    bucket = mapping.setdefault(key, [])
    for item in items:
        if item not in bucket:
            bucket.append(item)


def _append_global(target: list[Any], items: list[Any]) -> None:
    for item in items:
        if item not in target:
            target.append(item)


def extract_cobol_literals(
    cobol_source: str,
    copybook_texts: list[str] | None = None,
    source_format: str = "fixed",
) -> ExtractedLiterals:
    """Extract string and numeric boundaries/literals from COBOL copybooks and procedure logic."""
    result = ExtractedLiterals()
    all_texts = list(copybook_texts or []) + [cobol_source]

    cond_88_map: dict[str, tuple[str, list[str], list[Decimal]]] = {}
    last_data_field: str | None = None

    for text in all_texts:
        lines = _normalize_cobol_text(text, source_format)
        stmts = _split_periods_outside_quotes(" ".join(lines))

        # Pass 1: data declarations, VALUE clauses, and 88-level conditions
        for stmt in stmts:
            m88 = _LEVEL_88_RE.match(stmt)
            if m88:
                cond_name = m88.group(1).upper()
                val_clause = m88.group(2)
                strs, nums = _extract_strings_and_numbers(val_clause)
                if last_data_field is not None:
                    _append_unique(result.per_field_strings, last_data_field, strs)
                    _append_unique(result.per_field_numerics, last_data_field, nums)
                    cond_88_map[cond_name] = (last_data_field, strs, nums)
                _append_global(result.global_strings, strs)
                _append_global(result.global_numerics, nums)
                continue

            mdata = re.match(r"^(\d{2})\s+([A-Z0-9-]+)\b", stmt, re.IGNORECASE)
            if mdata:
                lvl = int(mdata.group(1))
                dname = mdata.group(2).upper()
                if lvl not in {66, 77, 88} and dname != "FILLER":
                    last_data_field = dname
                mv = _DATA_VALUE_RE.match(stmt)
                if mv and lvl not in {66, 88}:
                    strs, nums = _extract_strings_and_numbers(mv.group(3))
                    if dname != "FILLER":
                        _append_unique(result.per_field_strings, dname, strs)
                        _append_unique(result.per_field_numerics, dname, nums)
                    _append_global(result.global_strings, strs)
                    _append_global(result.global_numerics, nums)

        # Pass 2: procedural IF / EVALUATE / WHEN / UNTIL comparisons
        eval_stack: list[str | None] = []
        for raw_line in lines:
            upper_line = raw_line.upper()

            # Check EVALUATE / END-EVALUATE tracking
            if "END-EVALUATE" in upper_line:
                if eval_stack:
                    eval_stack.pop()
            else:
                mev = _EVALUATE_RE.search(raw_line)
                if mev:
                    subj = mev.group(1).upper()
                    eval_stack.append(None if subj in {"TRUE", "FALSE"} else subj)

            # Relational comparisons: FIELD OP LITERAL or LITERAL OP FIELD
            for mcmp in _CMP_FWD_RE.finditer(raw_line):
                fname = mcmp.group(1).upper()
                strs, nums = _extract_strings_and_numbers(mcmp.group(2))
                _append_unique(result.per_field_strings, fname, strs)
                _append_unique(result.per_field_numerics, fname, nums)
                _append_global(result.global_strings, strs)
                _append_global(result.global_numerics, nums)

            for mcmp in _CMP_REV_RE.finditer(raw_line):
                fname = mcmp.group(2).upper()
                strs, nums = _extract_strings_and_numbers(mcmp.group(1))
                _append_unique(result.per_field_strings, fname, strs)
                _append_unique(result.per_field_numerics, fname, nums)
                _append_global(result.global_strings, strs)
                _append_global(result.global_numerics, nums)

            # WHEN clauses inside EVALUATE <FIELD>
            mwhen = _WHEN_RE.search(raw_line)
            if mwhen:
                when_body = mwhen.group(1).strip()
                if not when_body.upper().startswith("OTHER"):
                    strs, nums = _extract_strings_and_numbers(when_body)
                    active_subj = eval_stack[-1] if eval_stack else None
                    if active_subj is not None:
                        _append_unique(result.per_field_strings, active_subj, strs)
                        _append_unique(result.per_field_numerics, active_subj, nums)
                    _append_global(result.global_strings, strs)
                    _append_global(result.global_numerics, nums)

            # Referenced 88-level condition names inside procedural logic
            for cond_name, (parent_field, strs, nums) in cond_88_map.items():
                if re.search(rf"\b{re.escape(cond_name)}\b", upper_line):
                    _append_unique(result.per_field_strings, parent_field, strs)
                    _append_unique(result.per_field_numerics, parent_field, nums)

    return result


def _expand_numeric_for_field(field: FieldSpec, boundaries: list[Decimal]) -> list[Decimal]:
    ulp = Decimal(10) ** (-field.frac_digits)
    min_v = field.min_value
    max_v = field.max_value
    out: list[Decimal] = []
    seen: set[Decimal] = set()

    for raw in boundaries:
        try:
            base = raw.quantize(ulp)
        except InvalidOperation:
            continue
        for cand in (base - ulp, base, base + ulp):
            if min_v is not None and cand < min_v:
                continue
            if max_v is not None and cand > max_v:
                continue
            if cand not in seen:
                seen.add(cand)
                out.append(cand)
    return out


def _expand_strings_for_field(field: FieldSpec, raw_strings: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    # Add exact extracted literals first so distinct branches precede case/padding variants.
    for s in raw_strings:
        if len(s) <= field.length and s not in seen:
            seen.add(s)
            out.append(s)
    for s in raw_strings:
        if len(s) > field.length:
            continue
        variants = [
            s.lower(),
            s.upper(),
            s.swapcase(),
            s + " ",
            s.ljust(field.length, " "),
        ]
        for v in variants:
            if len(v) <= field.length and v not in seen:
                seen.add(v)
                out.append(v)
    return out


class InputGenerator:
    """Generates reproducible input batches from COBOL literals, type boundaries, and seeded randomness."""

    def __init__(self, seed: int = 42) -> None:
        self.seed = seed

    def _zero_value(self, field: FieldSpec) -> Any:
        if field.kind == PicKind.ALPHANUMERIC:
            return ""
        if field.frac_digits > 0:
            return Decimal("0").quantize(Decimal(10) ** (-field.frac_digits))
        return Decimal("0")

    def _neutral_active_value(
        self,
        field: FieldSpec,
        field_pool: list[Any],
        extracted_strings: list[str],
    ) -> Any:
        if field.kind == PicKind.ALPHANUMERIC:
            # Pick a short neutral string that avoids triggering 88-level guard literals if possible.
            guard_set = {s.rstrip() for s in extracted_strings}
            for cand in ("_", "~", " ", ""):
                c = cand[: field.length]
                if c.rstrip() not in guard_set:
                    return c
            return ""
        # Pick smallest positive value (preferring 1 if valid) so <= 0 guards do not short-circuit.
        positives = sorted(v for v in field_pool if isinstance(v, Decimal) and v > 0)
        one = Decimal("1").quantize(Decimal(10) ** (-field.frac_digits))
        if one in positives:
            return one
        if positives:
            return positives[0]
        return self._zero_value(field)

    def _random_value(self, rng: random.Random, field: FieldSpec) -> Any:
        if field.kind == PicKind.ALPHANUMERIC:
            length = rng.randint(0, field.length)
            return "".join(rng.choice(_ALPHA_CHARS) for _ in range(length))

        scale_factor = 10**field.frac_digits
        min_int = int((field.min_value or Decimal("0")) * scale_factor)
        max_int = int((field.max_value or Decimal("0")) * scale_factor)

        # Log-uniform magnitude across digit widths 1..total_digits (no hardcoded thresholds).
        max_digits = max(1, field.int_digits + field.frac_digits)
        chosen_digits = rng.randint(1, max_digits)
        mag_cap = min(abs(max_int), (10**chosen_digits) - 1)
        if field.signed:
            low = max(min_int, -mag_cap)
            high = min(max_int, mag_cap)
            raw_int = rng.randint(low, high)
        else:
            raw_int = rng.randint(0, max(0, mag_cap))

        if field.frac_digits > 0:
            return (Decimal(raw_int) / Decimal(scale_factor)).quantize(
                Decimal(10) ** (-field.frac_digits)
            )
        return Decimal(raw_int)

    def _build_field_pools(
        self,
        contract: ModuleContract,
        cobol_source: str | None,
    ) -> tuple[dict[str, list[Any]], ExtractedLiterals]:
        copybook_texts: list[str] = []
        seen_paths = set()
        for cpy in list(contract.copybook_paths) + (
            [contract.copybook_path] if contract.copybook_path is not None else []
        ):
            if cpy is not None and cpy not in seen_paths and cpy.exists():
                seen_paths.add(cpy)
                copybook_texts.append(cpy.read_text(encoding="utf-8"))

        extracted = (
            extract_cobol_literals(
                cobol_source,
                copybook_texts=copybook_texts,
                source_format=contract.source_format,
            )
            if cobol_source
            else extract_cobol_literals(
                "",
                copybook_texts=copybook_texts,
                source_format=contract.source_format,
            )
        )

        gotchas = select_relevant_gotchas(contract, cobol_source)
        active_ids = {g.id for g in gotchas}

        pools: dict[str, list[Any]] = {}
        for f in contract.input_record.data_fields:
            base_gotchas = generate_gotcha_values(f, active_ids)
            if f.kind == PicKind.ALPHANUMERIC:
                raw_strs = list(extracted.per_field_strings.get(f.name, []))
                for gs in extracted.global_strings:
                    if gs not in raw_strs:
                        raw_strs.append(gs)
                from_code = _expand_strings_for_field(f, raw_strs)
            else:
                raw_nums = list(extracted.per_field_numerics.get(f.name, []))
                for gn in extracted.global_numerics:
                    if gn not in raw_nums:
                        raw_nums.append(gn)
                from_code = _expand_numeric_for_field(f, raw_nums)

            combined: list[Any] = []
            for item in from_code + base_gotchas:
                if item not in combined:
                    combined.append(item)
            pools[f.name] = combined
        return pools, extracted

    def generate(
        self,
        contract: ModuleContract,
        count: int = 500,
        cobol_source: str | None = None,
        seed_inputs: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        """Generate up to `count` inputs combining seed, extracted COBOL literals, boundaries, and random rows."""
        if count <= 0:
            return []

        rng = random.Random(self.seed)
        fields = contract.input_record.data_fields
        pools, extracted = self._build_field_pools(contract, cobol_source)

        cases: list[dict[str, Any]] = []
        if seed_inputs:
            cases.extend(dict(row) for row in seed_inputs[:count])

        zero_baseline = {f.name: self._zero_value(f) for f in fields}
        active_baseline = {
            f.name: self._neutral_active_value(
                f,
                pools[f.name],
                extracted.per_field_strings.get(f.name, []),
            )
            for f in fields
        }

        if len(cases) < count:
            cases.append(dict(zero_baseline))
        if len(cases) < count:
            cases.append(dict(active_baseline))

        # Single-field sweeps over neutral active baseline (prioritizes extracted code literals first)
        sweeps: list[dict[str, Any]] = []
        for f in fields:
            for val in pools[f.name]:
                row = dict(active_baseline)
                row[f.name] = val
                sweeps.append(row)

        # Sparse combinatorial pairs & triples over zero_baseline so threshold/optional fields
        # remain 0 while active inputs vary together (no field-name heuristics needed).
        nonzero_pools: dict[str, list[Any]] = {
            f.name: [
                v
                for v in pools[f.name]
                if (v != "" if f.kind == PicKind.ALPHANUMERIC else v != Decimal("0"))
            ]
            or pools[f.name]
            for f in fields
        }
        extracted_only: dict[str, list[Any]] = {}
        for f in fields:
            if f.kind == PicKind.ALPHANUMERIC:
                ex_vals = [s for s in extracted.per_field_strings.get(f.name, []) if len(s) <= f.length]
            else:
                ex_vals = _expand_numeric_for_field(f, extracted.per_field_numerics.get(f.name, []))
            extracted_only[f.name] = ex_vals

        def _pick_pool_val(f: FieldSpec) -> Any:
            ex = extracted_only.get(f.name)
            if ex and rng.random() < 0.5:
                return rng.choice(ex)
            return rng.choice(nonzero_pools[f.name])

        sparse_combos: list[dict[str, Any]] = []
        if len(fields) >= 2:
            pair_combos: list[dict[str, Any]] = []
            for i in range(len(fields)):
                for j in range(i + 1, len(fields)):
                    fi, fj = fields[i], fields[j]
                    for k_pair in range(2):
                        row = dict(zero_baseline)
                        if k_pair == 0:
                            row[fi.name] = nonzero_pools[fi.name][0]
                            row[fj.name] = nonzero_pools[fj.name][min(1, len(nonzero_pools[fj.name]) - 1)]
                        else:
                            row[fi.name] = _pick_pool_val(fi)
                            row[fj.name] = _pick_pool_val(fj)
                        pair_combos.append(row)

            triple_combos: list[dict[str, Any]] = []
            if len(fields) >= 3:
                literal_fields = [
                    f for f in fields if extracted.per_field_strings.get(f.name) or extracted.per_field_numerics.get(f.name)
                ]
                for idx in range(min(40, max(16, count // 3))):
                    if literal_fields and idx % 2 == 0 and len(fields) > 3:
                        others = [f for f in fields if f not in literal_fields[:2]]
                        chosen_fields = (literal_fields[:2] + rng.sample(others, min(len(others), max(1, 3 - len(literal_fields[:2])))))[:3]
                    else:
                        chosen_fields = rng.sample(fields, 3)
                    row = dict(zero_baseline)
                    for cf in chosen_fields:
                        row[cf.name] = _pick_pool_val(cf)
                    triple_combos.append(row)

            max_len = max(len(pair_combos), len(triple_combos))
            for k in range(max_len):
                if k < len(pair_combos):
                    sparse_combos.append(pair_combos[k])
                if k < len(triple_combos):
                    sparse_combos.append(triple_combos[k])

        # Interleave sparse combos, single-field sweeps, and dense/full pool combinations
        # so small budgets (count=25..80) and larger runs (count=200+) hit both isolated
        # and multi-field interacting branches.
        sweep_idx = 0
        sparse_idx = 0
        dense_toggle = 0
        combo_budget = min(count, len(cases) + max(40, min(500, (count * 3) // 4)))
        while len(cases) < combo_budget:
            turn = len(cases) % 3
            if turn == 0 and sparse_idx < len(sparse_combos):
                cases.append(sparse_combos[sparse_idx])
                sparse_idx += 1
            elif turn == 1 and sweep_idx < len(sweeps):
                cases.append(sweeps[sweep_idx])
                sweep_idx += 1
            else:
                if dense_toggle % 2 == 0:
                    cases.append({f.name: _pick_pool_val(f) for f in fields})
                else:
                    cases.append({f.name: rng.choice(pools[f.name]) for f in fields})
                dense_toggle += 1

        while sweep_idx < len(sweeps) and len(cases) < count:
            cases.append(sweeps[sweep_idx])
            sweep_idx += 1

        # Fill remainder with multi-scale seeded random inputs
        while len(cases) < count:
            cases.append({f.name: self._random_value(rng, f) for f in fields})

        return cases[:count]
