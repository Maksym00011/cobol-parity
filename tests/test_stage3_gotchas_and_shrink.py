"""Stage 3 tests: InputGenerator, golden gotcha catalog, InputShrinker, and clustering."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from cobol_parity.contract import load_contract
from cobol_parity.engine import DifferentialEngine
from cobol_parity.generator import InputGenerator
from cobol_parity.gotchas import select_relevant_gotchas
from cobol_parity.runners.gnucobol import GnuCobolRunner
from cobol_parity.runners.java import JavaRunner
from cobol_parity.shrinker import InputShrinker

PROJECT_ROOT = Path(__file__).resolve().parent.parent
GOTCHAS_DIR = PROJECT_ROOT / "examples" / "gotchas"
FEE_DIR = PROJECT_ROOT / "examples" / "fee_calc"

GOLDEN_GOTCHAS = [
    ("01_truncation", "g01_trunc.cbl", "G01Good.java", "G01Buggy.java"),
    ("02_silent_overflow", "g02_ovf.cbl", "G02Good.java", "G02Buggy.java"),
    ("03_unsigned_sign", "g03_sign.cbl", "G03Good.java", "G03Buggy.java"),
    ("04_intermediate_precision", "g04_prec.cbl", "G04Good.java", "G04Buggy.java"),
    ("05_ebcdic_collation", "g05_ebcdic.cbl", "G05Good.java", "G05Buggy.java"),
    ("06_comp3_packed", "g06_comp3.cbl", "G06Good.java", "G06Buggy.java"),
]


def test_generator_is_deterministic_and_selects_gotchas() -> None:
    contract = load_contract(FEE_DIR / "contract.yaml")
    src = (FEE_DIR / "fee_calc.cbl").read_text(encoding="utf-8")
    gotchas = select_relevant_gotchas(contract, src)
    ids = {g.id for g in gotchas}
    assert "truncation_vs_rounded" in ids
    assert "alphanumeric_padding_and_ebcdic" in ids

    batch_a = InputGenerator(seed=123).generate(contract, count=60, cobol_source=src)
    batch_b = InputGenerator(seed=123).generate(contract, count=60, cobol_source=src)
    assert len(batch_a) == 60
    assert batch_a == batch_b


@pytest.mark.parametrize("folder,cobol_name,good_name,buggy_name", GOLDEN_GOTCHAS)
def test_golden_gotcha_suite(
    folder: str,
    cobol_name: str,
    good_name: str,
    buggy_name: str,
) -> None:
    gdir = GOTCHAS_DIR / folder
    contract = load_contract(gdir / "contract.yaml")
    cobol_path = gdir / cobol_name
    inputs = InputGenerator(seed=42).generate(
        contract, count=120, cobol_source=cobol_path.read_text(encoding="utf-8")
    )

    legacy = GnuCobolRunner(source_path=cobol_path)
    good = JavaRunner(source_path=gdir / good_name)
    buggy = JavaRunner(source_path=gdir / buggy_name)
    try:
        good_report = DifferentialEngine(legacy, good).verify(contract, inputs)
        assert good_report.passed is True, f"{folder} Good Java failed: {good_report.format_text()}"

        buggy_report = DifferentialEngine(legacy, buggy).verify(contract, inputs)
        assert buggy_report.passed is False, f"{folder} Buggy Java was NOT caught!"
        assert len(buggy_report.clusters) >= 1
    finally:
        legacy.close()
        good.close()
        buggy.close()


def test_input_shrinker_and_report_clustering() -> None:
    contract = load_contract(FEE_DIR / "contract.yaml")
    legacy = GnuCobolRunner(source_path=FEE_DIR / "fee_calc.cbl")
    buggy = JavaRunner(source_path=FEE_DIR / "FeeCalcBuggy.java")
    try:
        big_failing = {
            "REQ-AMOUNT": Decimal("987654.33"),
            "REQ-RATE-BPS": 150,
            "REQ-TIER": "GOLD",
            "REQ-MIN-FEE": Decimal("0.00"),
            "REQ-MAX-FEE": Decimal("50000.00"),
        }
        shrunk = InputShrinker(legacy, buggy).shrink(contract, big_failing)
        assert shrunk.shrink_steps > 0
        assert Decimal(str(shrunk.minimal_input["REQ-AMOUNT"])) < big_failing["REQ-AMOUNT"]
        assert shrunk.field_diffs

        inputs = InputGenerator(seed=7).generate(contract, count=40)
        report = DifferentialEngine(legacy, buggy).verify(
            contract, inputs, shrink_clusters=True
        )
        assert report.passed is False
        assert report.clusters
        assert report.clusters[0].shrunk_example is not None
        md = report.format_markdown()
        assert "Discrepancy Clusters" in md
    finally:
        legacy.close()
        buggy.close()
