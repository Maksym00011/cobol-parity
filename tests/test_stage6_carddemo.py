"""Stage 6 tests: AWS CardDemo interest calculation FILE_IO pipeline and demo runner."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from cobol_parity.contract import load_contract
from cobol_parity.engine import DifferentialEngine
from cobol_parity.generator import InputGenerator
from cobol_parity.runners.gnucobol import GnuCobolRunner
from cobol_parity.runners.java import JavaRunner

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CARDDEMO_DIR = PROJECT_ROOT / "examples" / "carddemo"
INT_DIR = CARDDEMO_DIR / "int_calc"


def test_carddemo_int_calc_10000_inputs() -> None:
    contract = load_contract(INT_DIR / "contract.yaml")
    cobol_path = INT_DIR / "CARDINT.cbl"
    inputs = InputGenerator(seed=42).generate(
        contract, count=10_000, cobol_source=cobol_path.read_text(encoding="utf-8")
    )

    legacy = GnuCobolRunner(source_path=cobol_path)
    good = JavaRunner(source_path=INT_DIR / "CardIntGood.java")
    buggy = JavaRunner(source_path=INT_DIR / "CardIntBuggy.java")
    try:
        oracle = legacy.run_batch(contract, inputs)
        buggy_report = DifferentialEngine(legacy, buggy).verify(
            contract, inputs, precomputed_legacy=oracle
        )
        assert buggy_report.passed is False
        assert buggy_report.mismatched_cases > 0

        good_report = DifferentialEngine(legacy, good).verify(
            contract, inputs, precomputed_legacy=oracle
        )
        assert good_report.passed is True
        assert good_report.matched_cases == 10_000
    finally:
        legacy.close()
        good.close()
        buggy.close()


def test_carddemo_demo_script_end_to_end(tmp_path: Path) -> None:
    res = subprocess.run(
        [
            sys.executable,
            str(CARDDEMO_DIR / "run_demo.py"),
            "--count",
            "1000",
            "--out-dir",
            str(tmp_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"Demo failed:\n{res.stdout}\n{res.stderr}"
    assert "Verdict: CERTIFIED" in res.stdout
    assert (tmp_path / "certificate.md").exists()
    assert (tmp_path / "certificate.json").exists()
