"""Contract-driven scenario generator and decision coverage, on CBACT04C."""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import pytest

from cobol_parity.jobs import CobolJobRunner, JavaJobRunner, JobEngine, encode_dataset, load_job_contract
from cobol_parity.job_coverage import build_report, measure_job_coverage
from cobol_parity.scenario_gen import ScenarioGenerator, guided_generation

ROOT = Path(__file__).resolve().parent.parent
CASE = ROOT / "examples" / "carddemo" / "cbact04c"
sys.path.insert(0, str(CASE))

from scenarios import sample_scenario  # noqa: E402


@pytest.fixture(scope="module")
def contract():
    return load_job_contract(CASE / "contract.yaml")


def test_generator_is_deterministic(contract):
    assert ScenarioGenerator(contract, seed=3).scenario(5) == ScenarioGenerator(contract, seed=3).scenario(5)
    assert ScenarioGenerator(contract, seed=3).scenario(5) != ScenarioGenerator(contract, seed=4).scenario(5)


def test_domains_link_datasets(contract):
    gen = ScenarioGenerator(contract, seed=1)
    linked = 0
    for s in gen.scenarios(40):
        accounts = {r["ACCT-ID"] for r in s["ACCTFILE"]}
        xref_accounts = {r["XREF-ACCT-ID"] for r in s["XREFFILE"]}
        balances = {r["TRANCAT-ACCT-ID"] for r in s["TCATBALF"]}
        groups = {r["ACCT-GROUP-ID"] for r in s["ACCTFILE"]}
        disc_groups = {r["DIS-ACCT-GROUP-ID"] for r in s["DISCGRP"]}
        # every value comes from the same small per-scenario pool
        assert len(accounts | xref_accounts | balances) <= gen.pool_size[1]
        if balances and balances <= accounts and balances <= xref_accounts and groups <= disc_groups:
            linked += 1
    assert linked >= 15  # most scenarios are complete enough for lookups to hit


def test_generated_scenarios_respect_unique_keys(contract):
    gen = ScenarioGenerator(contract, seed=2)
    for s in gen.scenarios(30):
        for ds in contract.datasets:
            if ds.is_input:
                # encode_dataset raises on duplicate unique keys
                encode_dataset(ds, s[ds.dd_name], contract.sign_encoding)


def test_literals_come_from_the_program(contract):
    gen = ScenarioGenerator(contract, seed=0)
    assert "DEFAULT" in gen.string_literals


def test_unknown_domain_field_is_rejected(contract):
    bad = replace(contract, generator_config={"domains": {"x": ["ACCTFILE.NO-SUCH-FIELD"]}})
    with pytest.raises(ValueError, match="NO-SUCH-FIELD"):
        ScenarioGenerator(bad)


def test_guided_generation_covers_every_reachable_outcome(contract):
    gen = ScenarioGenerator(contract, seed=1)
    result = guided_generation(contract, gen.scenario, budget=400, patience=400)
    assert result.uncovered == set()
    assert len(result.reachable) == 62
    assert len(result.corpus) <= 10

    # The small corpus alone reproduces full coverage, with no exclusion contradicted.
    report = measure_job_coverage(contract, result.corpus)
    assert report.uncovered == []
    assert report.contradicted == []
    assert len(report.covered) == 62


def test_exclusion_contradicted_by_execution_is_reported(contract):
    bogus = replace(
        contract,
        coverage_config={"exclude": [{"paragraph": "1100-GET-ACCT-DATA", "outcome": "true", "reason": "wrong"}]},
    )
    report = build_report(bogus, hits={}, scenarios=0)
    assert report.contradicted == []
    with CobolJobRunner(contract, coverage=True) as runner:
        runner.run(sample_scenario(contract))  # reads accounts successfully
        report = build_report(bogus, runner.line_hits(), scenarios=1)
    assert sorted(o.decision.line for o in report.contradicted) == [378, 383]  # both IFs of 1100
    assert "Exclusions contradicted" in report.format_markdown()


def test_generic_generator_catches_idiomatic_and_passes_faithful(contract):
    scenarios = ScenarioGenerator(contract, seed=1).scenarios(60)
    with CobolJobRunner(contract) as cobol:
        with JavaJobRunner(contract, CASE / "java" / "Cbact04c.java") as java:
            assert JobEngine(contract, cobol, java).verify(scenarios).matched == 60
        with JavaJobRunner(contract, CASE / "java" / "Cbact04cIdiomatic.java") as java:
            assert JobEngine(contract, cobol, java).verify(scenarios).matched < 60
