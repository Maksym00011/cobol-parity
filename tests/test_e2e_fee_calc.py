"""End-to-end differential verification tests using real GnuCOBOL and JDK 21."""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from cobol_parity.contract import ExecutionMode, load_contract
from cobol_parity.engine import DifferentialEngine
from cobol_parity.runner import RunnerError
from cobol_parity.runners.gnucobol import GnuCobolRunner
from cobol_parity.runners.java import JavaRunner

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FEE_DIR = PROJECT_ROOT / "examples" / "fee_calc"


def test_e2e_fee_calc_good_matches_100_percent() -> None:
    contract = load_contract(FEE_DIR / "contract.yaml")
    inputs = json.loads((FEE_DIR / "sample_inputs.json").read_text(encoding="utf-8"))

    legacy = GnuCobolRunner(source_path=FEE_DIR / "fee_calc.cbl")
    candidate = JavaRunner(source_path=FEE_DIR / "FeeCalcGood.java")
    report = DifferentialEngine(legacy, candidate).verify(contract, inputs)

    assert report.total_cases == len(inputs)
    assert report.matched_cases == len(inputs)
    assert report.mismatched_cases == 0
    assert report.match_rate == 1.0
    assert report.passed is True


def test_e2e_fee_calc_buggy_catches_rounding_discrepancies() -> None:
    contract = load_contract(FEE_DIR / "contract.yaml")
    inputs = json.loads((FEE_DIR / "sample_inputs.json").read_text(encoding="utf-8"))

    legacy = GnuCobolRunner(source_path=FEE_DIR / "fee_calc.cbl")
    candidate = JavaRunner(source_path=FEE_DIR / "FeeCalcBuggy.java")
    report = DifferentialEngine(legacy, candidate).verify(contract, inputs)

    assert report.passed is False
    assert report.mismatched_cases > 0
    assert report.matched_cases > 0

    first_diff = report.diffs[0]
    by_field = {fd.field_name: fd for fd in first_diff.field_diffs}
    assert "RES-FEE" in by_field
    assert "RES-NET-AMOUNT" in by_field
    # Case #1 is 33.33 @ 150 bps -> COBOL truncates 0.49995 to 0.49, buggy Java rounds to 0.50.
    assert first_diff.case_index == 1
    assert by_field["RES-FEE"].expected == Decimal("0.49")
    assert by_field["RES-FEE"].actual == Decimal("0.50")


def test_file_io_mode_requires_file_bindings() -> None:
    contract = replace(load_contract(FEE_DIR / "contract.yaml"), mode=ExecutionMode.FILE_IO)
    inputs = json.loads((FEE_DIR / "sample_inputs.json").read_text(encoding="utf-8"))[:1]

    with pytest.raises(RunnerError, match="input_files"):
        GnuCobolRunner(source_path=FEE_DIR / "fee_calc.cbl").run_batch(contract, inputs)

    with pytest.raises(RunnerError, match="input_files"):
        JavaRunner(source_path=FEE_DIR / "FeeCalcGood.java").run_batch(contract, inputs)


def test_cli_run_exit_codes_and_json_output() -> None:
    cli_bin = Path(sys.executable).parent / "cobol-parity"
    if not cli_bin.exists():
        cmd_prefix = [sys.executable, "-m", "cobol_parity.cli"]
    else:
        cmd_prefix = [str(cli_bin)]

    good_res = subprocess.run(
        [
            *cmd_prefix,
            "run",
            "--contract",
            str(FEE_DIR / "contract.yaml"),
            "--cobol",
            str(FEE_DIR / "fee_calc.cbl"),
            "--java",
            str(FEE_DIR / "FeeCalcGood.java"),
            "--inputs",
            str(FEE_DIR / "sample_inputs.json"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert good_res.returncode == 0
    assert "[PASS]" in good_res.stdout
    assert "100.0% match" in good_res.stdout

    buggy_res = subprocess.run(
        [
            *cmd_prefix,
            "run",
            "--contract",
            str(FEE_DIR / "contract.yaml"),
            "--cobol",
            str(FEE_DIR / "fee_calc.cbl"),
            "--java",
            str(FEE_DIR / "FeeCalcBuggy.java"),
            "--inputs",
            str(FEE_DIR / "sample_inputs.json"),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert buggy_res.returncode == 1
    payload = json.loads(buggy_res.stdout)
    assert payload["passed"] is False
    assert payload["mismatched_cases"] > 0
