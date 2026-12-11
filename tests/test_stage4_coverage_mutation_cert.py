"""Stage 4 tests: COBOL gcov coverage, Java mutation testing (BigDecimalMutator + PIT), waivers, certificate."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from cobol_parity.certificate import build_certificate
from cobol_parity.contract import load_contract
from cobol_parity.coverage import measure_cobol_coverage
from cobol_parity.engine import DifferentialEngine
from cobol_parity.generator import InputGenerator
from cobol_parity.mutation import BigDecimalMutator, PitestIntegration
from cobol_parity.runners.gnucobol import GnuCobolRunner
from cobol_parity.runners.java import JavaRunner
from cobol_parity.waivers import WaiverRule

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FEE_DIR = PROJECT_ROOT / "examples" / "fee_calc"


def test_cobol_coverage_detects_untaken_vs_taken_branches() -> None:
    contract = load_contract(FEE_DIR / "contract.yaml")
    cobol_path = FEE_DIR / "fee_calc.cbl"

    # Only negative amount -> hits error branch, skips GOLD/MIN/MAX fee calculation branches
    weak_inputs = [
        {
            "REQ-AMOUNT": Decimal("-10.00"),
            "REQ-RATE-BPS": 150,
            "REQ-TIER": "STD",
            "REQ-MIN-FEE": Decimal("0.00"),
            "REQ-MAX-FEE": Decimal("0.00"),
        }
    ]
    weak_cov = measure_cobol_coverage(contract, cobol_path, weak_inputs)
    assert weak_cov.total_lines > 0
    assert weak_cov.line_coverage_pct < 60.0
    assert len(weak_cov.uncovered_branches) > 0

    full_inputs = json.loads((FEE_DIR / "sample_inputs.json").read_text(encoding="utf-8"))
    full_cov = measure_cobol_coverage(contract, cobol_path, full_inputs)
    assert full_cov.line_coverage_pct == 100.0
    assert full_cov.uncovered_branches == []


def test_bigdecimal_mutator_and_pitest_integration(tmp_path: Path) -> None:
    contract = load_contract(FEE_DIR / "contract.yaml")
    cobol_path = FEE_DIR / "fee_calc.cbl"
    good_java = FEE_DIR / "FeeCalcGood.java"

    legacy = GnuCobolRunner(source_path=cobol_path)
    try:
        # Weak single input fails to kill rounding/GOLD/clamp mutants
        weak_inputs = [
            {
                "REQ-AMOUNT": Decimal("100.00"),
                "REQ-RATE-BPS": 100,
                "REQ-TIER": "STD",
                "REQ-MIN-FEE": Decimal("0.00"),
                "REQ-MAX-FEE": Decimal("0.00"),
            }
        ]
        weak_oracle = legacy.run_batch(contract, weak_inputs)
        weak_mut = BigDecimalMutator().run(contract, good_java, weak_inputs, weak_oracle)

        strong_inputs = InputGenerator(seed=42).generate(
            contract, count=200, cobol_source=cobol_path.read_text(encoding="utf-8")
        )
        strong_oracle = legacy.run_batch(contract, strong_inputs)
        strong_mut = BigDecimalMutator().run(contract, good_java, strong_inputs, strong_oracle)

        assert strong_mut.total_mutants >= 5
        assert strong_mut.mutation_score > weak_mut.mutation_score
        # 8/11 killed (3 remaining mutants are mathematically equivalent:
        # <0 vs <=0 on clamping `rawFee = minFee`, >0 vs >=0 on `rawFee = maxFee`, and 4-char "GOLD".trim()).
        assert strong_mut.killed_mutants >= 8
        assert strong_mut.mutation_score >= 0.7

        # Verify PIT Maven project generation & XML parsing
        pit_dir = PitestIntegration.generate_pitest_project(
            tmp_path / "pit_proj",
            contract,
            good_java,
            strong_inputs[:5],
            strong_oracle[:5],
        )
        assert (pit_dir / "pom.xml").exists()
        assert (pit_dir / "src" / "test" / "java" / "com" / "cobolparity" / "generated" / "ParityOracleTest.java").exists()
    finally:
        legacy.close()

    sample_xml = """<mutations>
      <mutation detected='true' status='KILLED'>
        <mutator>org.pitest.mutationtest.engine.gregor.mutators.ConditionalsBoundaryMutator</mutator>
        <lineNumber>20</lineNumber>
        <description>changed conditional boundary</description>
      </mutation>
      <mutation detected='false' status='SURVIVED'>
        <mutator>org.pitest.mutationtest.engine.gregor.mutators.MathMutator</mutator>
        <lineNumber>31</lineNumber>
        <description>replaced math</description>
      </mutation>
    </mutations>"""
    pit_report = PitestIntegration.parse_pitest_mutations_xml(sample_xml)
    assert pit_report.total_mutants == 2
    assert pit_report.killed_mutants == 1
    assert pit_report.mutation_score == 0.5


def test_waivers_and_module_certificate() -> None:
    contract = load_contract(FEE_DIR / "contract.yaml")
    inputs = json.loads((FEE_DIR / "sample_inputs.json").read_text(encoding="utf-8"))
    cobol_path = FEE_DIR / "fee_calc.cbl"
    buggy_path = FEE_DIR / "FeeCalcBuggy.java"

    legacy = GnuCobolRunner(source_path=cobol_path)
    buggy = JavaRunner(source_path=buggy_path)
    try:
        waivers = [
            WaiverRule(
                id="W-001",
                field_name="RES-FEE",
                reason="Approved 2-cent rounding variance during shadow period",
                approved_by="risk-committee",
                max_delta=Decimal("0.02"),
            ),
            WaiverRule(
                id="W-002",
                field_name="RES-NET-AMOUNT",
                reason="Approved 2-cent net rounding variance",
                approved_by="risk-committee",
                max_delta=Decimal("0.02"),
            ),
        ]
        report = DifferentialEngine(legacy, buggy).verify(contract, inputs, waivers=waivers)
        assert report.passed is True
        assert report.waived_cases == 4
        assert len(report.waived_diffs) == 8

        cov = measure_cobol_coverage(contract, cobol_path, inputs)
        cert = build_certificate(
            contract=contract,
            cobol_path=cobol_path,
            java_path=buggy_path,
            verification=report,
            contract_path=FEE_DIR / "contract.yaml",
            coverage=cov,
            seed=42,
        )
        assert cert.verdict == "CERTIFIED"
        md = cert.format_markdown()
        assert "Module Verification Certificate" in md
        assert "COBOL Coverage" in md
        parsed = json.loads(cert.to_json())
        assert parsed["verdict"] == "CERTIFIED"
        assert parsed["coverage"]["line_coverage_pct"] == 100.0
    finally:
        legacy.close()
        buggy.close()
