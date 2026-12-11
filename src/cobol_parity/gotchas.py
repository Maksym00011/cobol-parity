"""Catalog of COBOL-to-Java semantic gotchas and type-derived test value generators."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from cobol_parity.contract import FieldSpec, ModuleContract, PicKind, UsageKind


@dataclass(frozen=True)
class GotchaRule:
    """A documented semantic trap when translating COBOL to Java."""

    id: str
    name: str
    description: str
    cobol_pattern: str
    java_pitfall: str
    prompt_hint: str


GOTCHA_CATALOG: list[GotchaRule] = [
    GotchaRule(
        id="truncation_vs_rounded",
        name="COBOL truncation without ROUNDED vs Java HALF_UP",
        description="COBOL COMPUTE/MULTIPLY/DIVIDE without ROUNDED truncates toward zero.",
        cobol_pattern="COMPUTE / DIVIDE / MULTIPLY without ROUNDED",
        java_pitfall="Using RoundingMode.HALF_UP instead of RoundingMode.DOWN",
        prompt_hint=(
            "Match COBOL truncation exactly: when COBOL COMPUTE/DIVIDE/MULTIPLY lacks ROUNDED, "
            "use RoundingMode.DOWN (toward zero), NOT HALF_UP."
        ),
    ),
    GotchaRule(
        id="silent_high_order_overflow",
        name="Silent high-order digit truncation on overflow",
        description="Without ON SIZE ERROR, COBOL silently drops leading overflow digits.",
        cobol_pattern="Arithmetic target PIC without ON SIZE ERROR",
        java_pitfall="Java BigDecimal keeps all high-order digits instead of truncating modulo 10^N",
        prompt_hint=(
            "Watch target PIC digit widths: COBOL without ON SIZE ERROR silently truncates "
            "high-order digits modulo 10^(int_digits) instead of overflowing."
        ),
    ),
    GotchaRule(
        id="unsigned_negative_strip",
        name="Unsigned PIC 9 silently strips negative sign",
        description="Storing a negative result into unsigned PIC 9 keeps magnitude (abs value).",
        cobol_pattern="MOVE or COMPUTE into unsigned PIC 9(...)",
        java_pitfall="Keeping negative sign in BigDecimal when target COBOL variable has no 'S'",
        prompt_hint=(
            "Unsigned COBOL targets (PIC 9 without S) strip the sign on assignment/COMPUTE: "
            "apply .abs() before storing into unsigned fields."
        ),
    ),
    GotchaRule(
        id="compute_intermediate_precision",
        name="Step-by-step intermediate truncation vs single BigDecimal expression",
        description="Multi-statement COBOL arithmetic truncates at each intermediate WS variable.",
        cobol_pattern="Multiple sequential COMPUTE statements storing into WS-* fields",
        java_pitfall="Combining multi-step COBOL formulas into one unrounded expression",
        prompt_hint=(
            "Preserve intermediate variable scales and rounding/truncation at every COBOL "
            "statement boundary rather than fusing formulas."
        ),
    ),
    GotchaRule(
        id="alphanumeric_padding_and_ebcdic",
        name="EBCDIC collation order and fixed-length space padding",
        description="EBCDIC orders lowercase < uppercase < digits ('a' < 'A' < '0'), opposite ASCII.",
        cobol_pattern="PIC X comparisons, ALPHABET EBCDIC, trailing spaces",
        java_pitfall="Using String.compareTo (ASCII) or case-insensitive comparisons",
        prompt_hint=(
            "Respect fixed-width space padding and EBCDIC collating sequence when specified "
            "(lowercase < uppercase < digits in EBCDIC, unlike ASCII)."
        ),
    ),
    GotchaRule(
        id="comp3_packed_boundaries",
        name="COMP-3 packed decimal boundaries and sign nibbles",
        description="Packed decimal fields carry exact decimal scale and strict digit bounds.",
        cobol_pattern="USAGE COMP-3 / PACKED-DECIMAL",
        java_pitfall="Float/double precision drift or wrong packed nibble sign handling",
        prompt_hint=(
            "Use exact BigDecimal arithmetic for all COMP-3 packed decimal fields; never use double."
        ),
    ),
    GotchaRule(
        id="group_move_and_redefines",
        name="Group MOVE byte semantics and REDEFINES overlays",
        description="Group moves copy raw bytes space/zero-padded; REDEFINES shares storage.",
        cobol_pattern="REDEFINES or group-level MOVE",
        java_pitfall="Treating overlaid or group fields as independent unpadded objects",
        prompt_hint=(
            "Ensure REDEFINES views read/write the same underlying fixed-width bytes and "
            "alphanumeric moves right-pad with spaces."
        ),
    ),
]


def select_relevant_gotchas(
    contract: ModuleContract,
    cobol_source: str | None = None,
) -> list[GotchaRule]:
    """Return GotchaRules relevant to the contract's fields and optional COBOL source."""
    upper_src = (cobol_source or "").upper()
    all_fields = contract.input_record.fields + contract.output_record.fields

    has_decimal = any(f.frac_digits > 0 for f in all_fields)
    has_unsigned = any(f.is_numeric and not f.signed for f in all_fields)
    has_signed = any(f.is_numeric and f.signed for f in all_fields)
    has_alpha = any(f.kind == PicKind.ALPHANUMERIC for f in all_fields)
    has_comp3 = any(f.usage == UsageKind.COMP_3 for f in all_fields)
    has_redefines = any(f.redefines is not None for f in all_fields)

    selected_ids: set[str] = set()
    if has_decimal or "COMPUTE" in upper_src or "DIVIDE" in upper_src:
        selected_ids.add("truncation_vs_rounded")
        selected_ids.add("compute_intermediate_precision")
    if has_unsigned or has_signed:
        selected_ids.add("silent_high_order_overflow")
    if has_unsigned or "PIC 9" in upper_src:
        selected_ids.add("unsigned_negative_strip")
    if has_alpha or "EBCDIC" in upper_src:
        selected_ids.add("alphanumeric_padding_and_ebcdic")
    if has_comp3 or "COMP-3" in upper_src or "PACKED-DECIMAL" in upper_src:
        selected_ids.add("comp3_packed_boundaries")
    if has_redefines or "REDEFINES" in upper_src:
        selected_ids.add("group_move_and_redefines")

    return [rule for rule in GOTCHA_CATALOG if rule.id in selected_ids]


def _clamp_decimal(field: FieldSpec, value: Decimal) -> Decimal | None:
    if not field.is_numeric:
        return None
    scale = Decimal(10) ** (-field.frac_digits)
    q = value.quantize(scale)
    min_v = field.min_value
    max_v = field.max_value
    if min_v is not None and q < min_v:
        return None
    if max_v is not None and q > max_v:
        return None
    return q


def generate_gotcha_values(
    field: FieldSpec,
    active_gotcha_ids: set[str] | None = None,
) -> list[Any]:
    """Generate purely type-derived boundary and trap values valid for this FieldSpec."""
    active = active_gotcha_ids or {g.id for g in GOTCHA_CATALOG}

    if field.kind == PicKind.ALPHANUMERIC:
        raw_candidates = ["", " ", "A", "a", "0", "9"]
        if "alphanumeric_padding_and_ebcdic" in active:
            raw_candidates.extend(["aA", "Aa", "0A", "A ", " a", " " * field.length, "Z" * field.length])
        seen: list[str] = []
        for s in raw_candidates:
            trimmed = s[: field.length]
            if trimmed not in seen:
                seen.append(trimmed)
        return seen

    ulp = Decimal(10) ** (-field.frac_digits)
    candidates: list[Decimal] = [Decimal("0")]

    if field.frac_digits >= 3:
        # Rounding midpoint x.xx5 triggers 2-decimal vs 3-decimal boundary traps.
        candidates.extend([Decimal("0.005"), Decimal("1.005"), Decimal("0.375")])
        if field.signed:
            candidates.extend([Decimal("-0.005"), Decimal("-1.005")])
    elif field.frac_digits > 0:
        half_unit = Decimal("0.5").quantize(ulp) if field.frac_digits == 1 else Decimal("0.05")
        candidates.extend([Decimal("37.37"), Decimal("137.37"), Decimal("1.37"), Decimal("0.37"), half_unit, Decimal("0.50"), Decimal("1.05")])
    else:
        # Coprime small integers expose integer division truncation vs HALF_UP.
        candidates.extend([Decimal("37"), Decimal("13"), Decimal("7"), Decimal("3")])

    candidates.extend([Decimal("1"), Decimal("2"), ulp, ulp * 2, ulp * 5])

    if field.min_value is not None:
        candidates.append(field.min_value)
        if field.signed and field.min_value + ulp <= Decimal("0"):
            candidates.append(field.min_value + ulp)
    if field.max_value is not None:
        candidates.append(field.max_value)
        if field.max_value - ulp >= Decimal("0"):
            candidates.append(field.max_value - ulp)

    if field.signed:
        candidates.extend([-ulp, -(ulp * 5), Decimal("-1"), Decimal("-3")])

    if "silent_high_order_overflow" in active and field.max_value is not None:
        half_max = (field.max_value / Decimal("2")).quantize(ulp)
        candidates.append(half_max)
        if half_max + ulp <= field.max_value:
            candidates.append(half_max + ulp)

    # Include clean power-of-10 magnitudes within the field's digit width
    for exp in range(1, max(1, field.int_digits)):
        pow10 = Decimal(10) ** exp
        candidates.append(pow10)
        candidates.append(pow10 - ulp)
        if field.signed:
            candidates.append(-pow10)

    valid: list[Decimal] = []
    seen_dec: set[Decimal] = set()
    for c in candidates:
        clamped = _clamp_decimal(field, c)
        if clamped is not None and clamped not in seen_dec:
            seen_dec.add(clamped)
            valid.append(clamped)
    return valid
