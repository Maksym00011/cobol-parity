"""Contract-driven boundary, gotcha, and seeded random input generator."""

from __future__ import annotations

import random
from decimal import Decimal
from typing import Any

from cobol_parity.contract import FieldSpec, ModuleContract, PicKind
from cobol_parity.gotchas import generate_gotcha_values, select_relevant_gotchas

_ALPHA_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 "


class InputGenerator:
    """Generates reproducible input batches covering boundaries, gotchas, and random space."""

    def __init__(self, seed: int = 42) -> None:
        self.seed = seed

    def _zero_value(self, field: FieldSpec) -> Any:
        if field.kind == PicKind.ALPHANUMERIC:
            return ""
        if field.frac_digits > 0:
            return Decimal("0").quantize(Decimal(10) ** (-field.frac_digits))
        return Decimal("0")

    def _default_value(self, field: FieldSpec) -> Any:
        if field.kind == PicKind.ALPHANUMERIC:
            return ""
        # Keep min/max threshold/limit fields at 0 by default so they don't clamp primary logic.
        upper = field.name.upper()
        if any(tok in upper for tok in ("MIN", "MAX", "LIMIT", "CAP", "FLOOR")):
            return self._zero_value(field)
        if field.frac_digits > 0:
            candidate = Decimal("33.33") if (field.max_value or Decimal("0")) >= Decimal("33.33") else Decimal("1.00")
            return candidate.quantize(Decimal(10) ** (-field.frac_digits))
        return Decimal("150") if (field.max_value or Decimal("0")) >= Decimal("150") else Decimal("1")

    def _random_value(self, rng: random.Random, field: FieldSpec) -> Any:
        if field.kind == PicKind.ALPHANUMERIC:
            if rng.random() < 0.25:
                return rng.choice(["GOLD", "STD", "Y", "N", "A", "a", "0"])[: field.length]
            length = rng.randint(0, field.length)
            return "".join(rng.choice(_ALPHA_CHARS) for _ in range(length))

        scale_factor = 10**field.frac_digits
        min_int = int((field.min_value or Decimal("0")) * scale_factor)
        max_int = int((field.max_value or Decimal("0")) * scale_factor)

        upper = field.name.upper()
        if "MIN" in upper and rng.random() < 0.7:
            return self._zero_value(field)
        if "MAX" in upper and rng.random() < 0.5:
            return self._zero_value(field)

        # Bias 60% toward realistic small/medium values to exercise business logic branches,
        # and 40% across full field range to hit overflow/clamping paths.
        if rng.random() < 0.6:
            cap = min(max_int, 10000 * scale_factor)
            low = max(min_int, -1000 * scale_factor) if field.signed else 0
            raw_int = rng.randint(low, max(low, cap))
        else:
            raw_int = rng.randint(min_int, max_int)

        if field.frac_digits > 0:
            return (Decimal(raw_int) / Decimal(scale_factor)).quantize(
                Decimal(10) ** (-field.frac_digits)
            )
        return Decimal(raw_int)

    def generate(
        self,
        contract: ModuleContract,
        count: int = 500,
        cobol_source: str | None = None,
        seed_inputs: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        """Generate up to `count` inputs combining seed, gotcha, boundary, and random rows."""
        if count <= 0:
            return []

        rng = random.Random(self.seed)
        fields = contract.input_record.data_fields
        gotchas = select_relevant_gotchas(contract, cobol_source)
        active_ids = {g.id for g in gotchas}

        pools: dict[str, list[Any]] = {
            f.name: generate_gotcha_values(f, active_ids) for f in fields
        }

        cases: list[dict[str, Any]] = []
        if seed_inputs:
            cases.extend(dict(row) for row in seed_inputs[:count])

        # 1. Non-clamping baseline + single-field sweeps
        baseline = {f.name: self._default_value(f) for f in fields}
        if len(cases) < count:
            cases.append(dict(baseline))

        sweeps: list[dict[str, Any]] = []
        for field in fields:
            for val in pools[field.name]:
                row = dict(baseline)
                row[field.name] = val
                sweeps.append(row)

        # 2. Interleave single-field sweeps and mixed gotcha combinations early
        # so even small batches (count=25..80) hit multi-field interactions.
        sweep_idx = 0
        gotcha_budget = min(count, len(cases) + max(20, min(300, count // 2)))
        while len(cases) < gotcha_budget:
            if sweep_idx < len(sweeps) and (len(cases) % 2 == 0 or len(cases) < 10):
                cases.append(sweeps[sweep_idx])
                sweep_idx += 1
            else:
                cases.append({f.name: rng.choice(pools[f.name]) for f in fields})

        while sweep_idx < len(sweeps) and len(cases) < count:
            cases.append(sweeps[sweep_idx])
            sweep_idx += 1

        # 3. Seeded random coverage for the remainder
        while len(cases) < count:
            cases.append({f.name: self._random_value(rng, f) for f in fields})

        return cases[:count]
