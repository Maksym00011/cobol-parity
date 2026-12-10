"""Stage 5 tests: Self-healing LLM translation loop (MockLLMClient) and audit CLI."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from cobol_parity.contract import load_contract
from cobol_parity.generator import InputGenerator
from cobol_parity.llm.client import MockLLMClient
from cobol_parity.translator import SelfHealingTranslator, TranslationStatus

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FEE_DIR = PROJECT_ROOT / "examples" / "fee_calc"


def test_self_healing_recovers_from_compile_error_and_rounding_bug() -> None:
    contract = load_contract(FEE_DIR / "contract.yaml")
    cobol_path = FEE_DIR / "fee_calc.cbl"
    inputs = InputGenerator(seed=42).generate(
        contract, count=40, cobol_source=cobol_path.read_text(encoding="utf-8")
    )

    broken_syntax = "public class FeeCalcGen { broken syntax"
    buggy_java = (FEE_DIR / "FeeCalcBuggy.java").read_text(encoding="utf-8").replace(
        "FeeCalcBuggy", "FeeCalcGen"
    )
    good_java = (FEE_DIR / "FeeCalcGood.java").read_text(encoding="utf-8").replace(
        "FeeCalcGood", "FeeCalcGen"
    )

    mock = MockLLMClient(
        responses=[
            broken_syntax,
            f"```java\n{buggy_java}\n```",
            f"```java\n{good_java}\n```",
        ]
    )

    result = SelfHealingTranslator(mock, shrinker_enabled=True, max_iterations=5).translate_and_verify(
        contract=contract,
        cobol_path=cobol_path,
        inputs=inputs,
        class_name="FeeCalcGen",
    )

    assert result.status == TranslationStatus.VERIFIED
    assert len(result.iterations) == 3
    assert result.iterations[0].compile_error is not None
    assert result.iterations[1].mismatched_cases > 0
    assert len(result.iterations[1].shrunk_examples) >= 1
    assert result.iterations[2].mismatched_cases == 0
    assert result.final_report is not None
    assert result.final_report.passed is True

    # Verify prompt 1 injected COBOL truncation gotcha and prompt 3 received shrunk example
    initial_prompt_text = "\n".join(m.content for m in mock.calls[0])
    assert "RoundingMode.DOWN" in initial_prompt_text
    repair_prompt_text = "\n".join(m.content for m in mock.calls[2])
    assert "Minimal counterexamples" in repair_prompt_text


def test_self_healing_marks_needs_human_when_budget_exhausted() -> None:
    contract = load_contract(FEE_DIR / "contract.yaml")
    cobol_path = FEE_DIR / "fee_calc.cbl"
    inputs = InputGenerator(seed=42).generate(contract, count=25)
    buggy_java = (FEE_DIR / "FeeCalcBuggy.java").read_text(encoding="utf-8").replace(
        "FeeCalcBuggy", "FeeCalcStuck"
    )

    mock = MockLLMClient(responses=[buggy_java, buggy_java])
    result = SelfHealingTranslator(mock, shrinker_enabled=True, max_iterations=2).translate_and_verify(
        contract=contract,
        cobol_path=cobol_path,
        inputs=inputs,
        class_name="FeeCalcStuck",
    )
    assert result.status == TranslationStatus.NEEDS_HUMAN
    assert len(result.iterations) == 2


def test_cli_audit_independent_auditor_mode(tmp_path: Path) -> None:
    cli_bin = Path(sys.executable).parent / "cobol-parity"
    cmd_prefix = [str(cli_bin)] if cli_bin.exists() else [sys.executable, "-m", "cobol_parity.cli"]

    cert_json = tmp_path / "cert.json"
    cert_md = tmp_path / "cert.md"
    res = subprocess.run(
        [
            *cmd_prefix,
            "audit",
            "--contract",
            str(FEE_DIR / "contract.yaml"),
            "--cobol",
            str(FEE_DIR / "fee_calc.cbl"),
            "--java",
            str(FEE_DIR / "FeeCalcGood.java"),
            "--count",
            "60",
            "--coverage",
            "--mutation",
            "--cert-json",
            str(cert_json),
            "--cert-md",
            str(cert_md),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0
    assert "CERTIFIED" in res.stdout
    assert cert_json.exists() and cert_md.exists()
    data = json.loads(cert_json.read_text(encoding="utf-8"))
    assert data["verdict"] == "CERTIFIED"
    assert data["verification"]["total_cases"] == 60
    assert data["coverage"]["line_coverage_pct"] > 0.0
    assert data["mutation"]["mutation_score"] > 0.0
