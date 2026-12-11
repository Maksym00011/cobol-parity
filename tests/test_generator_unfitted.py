"""Tests for the unfitted COBOL-driven InputGenerator and holdout benchmark programs."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from cobol_parity.contract import load_contract
from cobol_parity.coverage import measure_cobol_coverage
from cobol_parity.engine import DifferentialEngine
from cobol_parity.generator import InputGenerator, extract_cobol_literals
from cobol_parity.runners.gnucobol import GnuCobolRunner
from cobol_parity.runners.java import JavaRunner

PROJECT_ROOT = Path(__file__).resolve().parent.parent
HOLDOUT_DIR = PROJECT_ROOT / "examples" / "generator_holdout"


def test_no_hardcoded_business_heuristics_in_generator_or_gotchas() -> None:
    gen_src = (PROJECT_ROOT / "src" / "cobol_parity" / "generator.py").read_text(encoding="utf-8")
    got_src = (PROJECT_ROOT / "src" / "cobol_parity" / "gotchas.py").read_text(encoding="utf-8")
    combined = gen_src + "\n" + got_src

    for forbidden_literal in ('"GOLD"', '"STD"', "33.33", "19.99", '"FLOOR"', '"CAP"', '"LIMIT"'):
        assert forbidden_literal not in combined, f"Found residual fitted literal: {forbidden_literal}"


def test_extract_cobol_literals_if_evaluate_88_and_value() -> None:
    cpy_text = "\n".join(
        [
            "       01  SAMPLE-IN.",
            "           05  IN-REGION       PIC X(5).",
            "           05  IN-FLAG         PIC X(2).",
            "               88  FLAG-SKIP   VALUE 'SK'.",
            "           05  IN-AMT          PIC S9(6)V999.",
            "           05  IN-CODE         PIC 9(3) VALUE 420.",
        ]
    )
    cbl_text = "\n".join(
        [
            "       PROCEDURE DIVISION.",
            "           IF FLAG-SKIP",
            "               GOBACK",
            "           END-IF.",
            "           IF IN-AMT > 2500.000",
            "               CONTINUE",
            "           END-IF.",
            "           EVALUATE IN-REGION",
            "               WHEN 'ALPHA'",
            "                   CONTINUE",
            "               WHEN 'BETA'",
            "                   CONTINUE",
            "               WHEN 'GAMMA'",
            "                   CONTINUE",
            "               WHEN 'DELTA'",
            "                   CONTINUE",
            "               WHEN 'OMEGA'",
            "                   CONTINUE",
            "           END-EVALUATE.",
        ]
    )

    extracted = extract_cobol_literals(cbl_text, copybook_texts=[cpy_text], source_format="fixed")
    assert "SK" in extracted.per_field_strings["IN-FLAG"]
    assert Decimal("2500.000") in extracted.per_field_numerics["IN-AMT"]
    assert Decimal("420") in extracted.per_field_numerics["IN-CODE"]
    for region in ("ALPHA", "BETA", "GAMMA", "DELTA", "OMEGA"):
        assert region in extracted.per_field_strings["IN-REGION"]


def test_generator_expands_ulp_case_spaces_scale3_and_is_deterministic() -> None:
    contract = load_contract(HOLDOUT_DIR / "tax_bracket" / "contract.yaml")
    cbl_src = (HOLDOUT_DIR / "tax_bracket" / "TAXBRK.cbl").read_text(encoding="utf-8")

    batch_a = InputGenerator(seed=99).generate(contract, count=200, cobol_source=cbl_src)
    batch_b = InputGenerator(seed=99).generate(contract, count=200, cobol_source=cbl_src)
    assert batch_a == batch_b
    assert len(batch_a) == 200

    incomes = {row["REQ-INCOME"] for row in batch_a}
    # Extracted threshold 2500.00 -> X, X - 0.01, X + 0.01 + signed negative values
    assert Decimal("2500.00") in incomes
    assert Decimal("2499.99") in incomes
    assert Decimal("2500.01") in incomes
    assert any(val < 0 for val in incomes)

    regions = {row["REQ-REGION"] for row in batch_a}
    for expected_region in ("NORTH", "SOUTH", "EAST", "WEST", "INTL"):
        assert expected_region in regions
        assert expected_region.lower() in regions
    assert any(r.endswith(" ") and r.strip() in {"NORTH", "SOUTH", "EAST", "WEST", "INTL"} for r in regions)

    # Scale >= 3 field REQ-SURCHARGE includes x.xx5 values
    surcharges = {row["REQ-SURCHARGE"] for row in batch_a}
    assert any(str(s).endswith("5") for s in surcharges)
    assert Decimal("0.005") in surcharges or Decimal("1.005") in surcharges


def test_holdout_tax_bracket_parity_and_high_coverage() -> None:
    tdir = HOLDOUT_DIR / "tax_bracket"
    contract = load_contract(tdir / "contract.yaml")
    cbl_path = tdir / "TAXBRK.cbl"
    inputs = InputGenerator(seed=42).generate(
        contract, count=200, cobol_source=cbl_path.read_text(encoding="utf-8")
    )

    legacy = GnuCobolRunner(source_path=cbl_path)
    candidate = JavaRunner(source_path=tdir / "TaxBrkGood.java")
    try:
        report = DifferentialEngine(legacy, candidate).verify(contract, inputs)
        assert report.passed is True, report.format_text()
        assert report.matched_cases == 200
    finally:
        legacy.close()
        candidate.close()

    cov = measure_cobol_coverage(contract, cbl_path, inputs)
    assert cov.line_coverage_pct >= 90.0
    assert cov.uncovered_branches == []


def test_holdout_loan_risk_parity_and_high_coverage() -> None:
    ldir = HOLDOUT_DIR / "loan_risk"
    contract = load_contract(ldir / "contract.yaml")
    cbl_path = ldir / "LOANRISK.cbl"
    inputs = InputGenerator(seed=42).generate(
        contract, count=200, cobol_source=cbl_path.read_text(encoding="utf-8")
    )

    legacy = GnuCobolRunner(source_path=cbl_path)
    candidate = JavaRunner(source_path=ldir / "LoanRiskGood.java")
    try:
        report = DifferentialEngine(legacy, candidate).verify(contract, inputs)
        assert report.passed is True, report.format_text()
        assert report.matched_cases == 200
    finally:
        legacy.close()
        candidate.close()

    cov = measure_cobol_coverage(contract, cbl_path, inputs)
    assert cov.line_coverage_pct >= 90.0
