"""Batch-job mode on the unmodified AWS CardDemo program CBACT04C."""

from __future__ import annotations

import hashlib
import sys
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from cobol_parity.jobs import (
    CobolJobRunner,
    JavaJobRunner,
    JobEngine,
    KeySpec,
    _show,
    decode_dataset,
    load_job_contract,
)

ROOT = Path(__file__).resolve().parent.parent
CASE = ROOT / "examples" / "carddemo" / "cbact04c"
sys.path.insert(0, str(CASE))

from scenarios import random_scenarios, sample_scenario  # noqa: E402

# sha256 of app/cbl/CBACT04C.cbl in aws-samples/aws-mainframe-modernization-carddemo@59cc6c2
UPSTREAM_SHA256 = "5084bb8b0c9a0f0199f737487ae1863f12e43cabbdc459a62b6b67bedc683cc4"


@pytest.fixture(scope="module")
def contract():
    return load_job_contract(CASE / "contract.yaml")


@pytest.fixture(scope="module")
def cobol(contract):
    runner = CobolJobRunner(contract)
    yield runner
    runner.close()


def test_program_is_the_unmodified_upstream_source() -> None:
    assert hashlib.sha256((CASE / "CBACT04C.cbl").read_bytes()).hexdigest() == UPSTREAM_SHA256


def test_contract_resolves_indexed_keys(contract) -> None:
    assert contract.dataset("TCATBALF").keys == (KeySpec(0, 17),)
    assert contract.dataset("XREFFILE").keys == (KeySpec(0, 16), KeySpec(25, 11))
    assert contract.dataset("ACCTFILE").direction == "io"
    assert contract.dataset("TRANSACT").record_length == 350


def test_sample_data_runs_on_gnucobol(contract, cobol) -> None:
    result = cobol.run(sample_scenario(contract))
    assert result.return_code == 0 and not result.abended
    tx = decode_dataset(contract, "TRANSACT", result.outputs["TRANSACT"])
    assert len(tx) == 50
    assert tx[0]["TRAN-ID"] == "2022-07-18000001"
    assert tx[0]["TRAN-DESC"].startswith("Int. for a/c 00000000001")
    assert len(result.outputs["ACCTFILE"]) == 50


def test_last_account_is_never_rewritten(contract, cobol) -> None:
    """Legacy quirk: the PERFORM UNTIL loop exits before updating the final account."""
    scenario = sample_scenario(contract)
    before = {r["ACCT-ID"]: r for r in scenario["ACCTFILE"]}
    for row in scenario["ACCTFILE"]:
        row["ACCT-CURR-CYC-DEBIT"] = Decimal("12.34")
    after = decode_dataset(contract, "ACCTFILE", cobol.run(scenario).outputs["ACCTFILE"])
    last_id = max(before)
    by_id = {r["ACCT-ID"]: r for r in after}
    assert by_id[last_id]["ACCT-CURR-CYC-DEBIT"] == Decimal("12.34")
    assert all(r["ACCT-CURR-CYC-DEBIT"] == 0 for k, r in by_id.items() if k != last_id)


def test_faithful_translation_is_equivalent(contract, cobol) -> None:
    scenarios = [sample_scenario(contract)] + random_scenarios(contract, 40, seed=7)
    with JavaJobRunner(contract, CASE / "java" / "Cbact04c.java") as java:
        report = JobEngine(contract, cobol, java).verify(scenarios)
    assert report.passed, report.format_markdown()
    assert report.legacy_abends > 0  # the scenarios do reach the abend paths


def test_blind_llm_translation_is_equivalent(contract, cobol) -> None:
    """Written by a model that saw only the COBOL, copybooks and contract (docs/llm-runs.md)."""
    scenarios = [sample_scenario(contract)] + random_scenarios(contract, 40, seed=7)
    with JavaJobRunner(contract, CASE / "java" / "Cbact04cBlind.java") as java:
        report = JobEngine(contract, cobol, java).verify(scenarios)
    assert report.passed, report.format_markdown()


def test_idiomatic_translation_is_caught(contract, cobol) -> None:
    scenarios = [sample_scenario(contract)] + random_scenarios(contract, 40, seed=7)
    with JavaJobRunner(contract, CASE / "java" / "Cbact04cIdiomatic.java") as java:
        report = JobEngine(contract, cobol, java).verify(scenarios)
    assert not report.passed
    found = {(d, f) for (d, f, _), _, _ in report.clusters()}
    assert ("TRANSACT", "TRAN-AMT") in found  # HALF_UP instead of truncation
    assert ("ACCTFILE", "ACCT-CURR-CYC-DEBIT") in found  # updates the last account
    assert ("TRANSACT", "TRAN-DESC") in found  # spaces instead of uninitialised storage
    assert ("JOB", "ABEND") in found  # exception instead of a U999 abend


def test_hanging_candidate_is_reported_not_fatal(contract, cobol, tmp_path) -> None:
    src = tmp_path / "Hang.java"
    src.write_text("public class Hang { public static void main(String[] a) { while (true) {} } }")
    fast = replace(contract, timeout_seconds=3.0)
    with CobolJobRunner(fast) as legacy, JavaJobRunner(fast, src) as java:
        report = JobEngine(fast, legacy, java).verify([sample_scenario(fast)])
    assert [d.field_name for d in report.diffs] == ["TIMEOUT"]


def test_report_shows_invisible_bytes() -> None:
    assert _show("ab" + "\x00" * 20) == "ab\\x00×20"
    assert _show("Int. for a/c 00000000001" + " " * 5) == "Int. for a/c 00000000001␠×5"
