"""Second CardDemo job: CBTRN02C (daily transaction posting), unmodified.

Nothing here is specific to CBTRN02C except the contract: the same job runner,
generator and coverage code as for CBACT04C.
"""

from __future__ import annotations

import copy
import hashlib
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from cobol_parity.job_coverage import measure_job_coverage
from cobol_parity.jobs import CobolJobRunner, JavaJobRunner, JobEngine, decode_dataset, load_job_contract
from cobol_parity.scenario_gen import ScenarioGenerator, guided_generation

ROOT = Path(__file__).resolve().parent.parent
CASE = ROOT / "examples" / "carddemo" / "cbtrn02c"
sys.path.insert(0, str(CASE))

from cbtrn02c_data import sample_scenario  # noqa: E402

# sha256 of app/cbl/CBTRN02C.cbl in aws-samples/aws-mainframe-modernization-carddemo@59cc6c2
UPSTREAM_SHA256 = "708f3cadc555acab63f11e2f3238f5372ac7180e6b01197bf960d96bf0d2e83f"


@pytest.fixture(scope="module")
def contract():
    return load_job_contract(CASE / "contract.yaml")


@pytest.fixture(scope="module")
def cobol(contract):
    with CobolJobRunner(contract) as runner:
        yield runner


def test_program_is_upstream_unmodified() -> None:
    assert hashlib.sha256((CASE / "CBTRN02C.cbl").read_bytes()).hexdigest() == UPSTREAM_SHA256


def test_sample_data_run(contract, cobol) -> None:
    res = cobol.run(sample_scenario(contract))
    assert res.abend_code is None
    assert res.return_code == 4  # some transactions were rejected
    assert len(res.outputs["TRANFILE"]) == 262
    assert len(res.outputs["DALYREJS"]) == 38
    reasons = {r[350:354] for r in res.outputs["DALYREJS"]}
    assert reasons == {b"0102"}  # all rejects are over the credit limit
    assert len(res.outputs["TCATBALF"]) == 100  # 50 balance records created on the fly


def test_duplicate_transaction_id_posts_money_without_a_transaction(contract, cobol) -> None:
    """The account is rewritten before the transaction WRITE; a duplicate id then abends."""
    s = sample_scenario(contract)
    posted = {rec[:16].decode() for rec in cobol.run(s).outputs["TRANFILE"]}
    first = next(t for t in s["DALYTRAN"] if t["DALYTRAN-ID"] in posted)
    dup = copy.deepcopy(first)
    dup["DALYTRAN-AMT"] = first["DALYTRAN-AMT"] + Decimal("1000")
    res = cobol.run(dict(s, DALYTRAN=[first, dup]))
    assert res.abend_code == 999
    assert len(res.outputs["TRANFILE"]) == 1

    acct_id = next(x["XREF-ACCT-ID"] for x in s["XREFFILE"] if x["XREF-CARD-NUM"] == first["DALYTRAN-CARD-NUM"])
    before = next(a for a in s["ACCTFILE"] if a["ACCT-ID"] == acct_id)["ACCT-CURR-BAL"]
    after = next(a for a in decode_dataset(contract, "ACCTFILE", res.outputs["ACCTFILE"]) if a["ACCT-ID"] == acct_id)
    assert after["ACCT-CURR-BAL"] == before + first["DALYTRAN-AMT"] + dup["DALYTRAN-AMT"]


def test_generic_generator_covers_every_reachable_outcome(contract) -> None:
    result = guided_generation(contract, ScenarioGenerator(contract, seed=1).scenario, budget=300, patience=300)
    assert result.uncovered == set()
    report = measure_job_coverage(contract, result.corpus)
    assert report.contradicted == []
    assert len(report.covered) == 67


def test_blind_llm_translation_is_equivalent(contract, cobol) -> None:
    """Written by a model that saw only the COBOL, copybooks and contract (docs/llm-runs.md)."""
    java_file = CASE / "java" / "Cbtrn02cBlind.java"
    if not java_file.exists():
        pytest.skip("blind translation not added yet")
    scenarios = [sample_scenario(contract)] + ScenarioGenerator(contract, seed=7).scenarios(40)
    with JavaJobRunner(contract, java_file) as java:
        report = JobEngine(contract, cobol, java).verify(scenarios)
    assert report.passed, report.format_markdown()
