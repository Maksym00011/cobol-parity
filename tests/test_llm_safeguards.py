"""Tests for AnthropicClient defaults/env handling and SelfHealingTranslator safeguards."""

from __future__ import annotations

import threading
import time
from decimal import Decimal
from pathlib import Path

import pytest

from cobol_parity.comparator import FieldDiff
from cobol_parity.contract import load_contract
from cobol_parity.generator import InputGenerator
from cobol_parity.llm.client import AnthropicClient, LLMError, LLMMessage, MockLLMClient
from cobol_parity.llm.prompts import build_repair_prompt
from cobol_parity.report import VerificationReport
from cobol_parity.shrinker import ShrunkCounterexample
from cobol_parity.translator import SelfHealingTranslator, TranslationStatus

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FEE_DIR = PROJECT_ROOT / "examples" / "fee_calc"


def test_anthropic_client_defaults_models_and_strict_env_key(monkeypatch: pytest.MonkeyPatch) -> None:
    default_client = AnthropicClient()
    assert default_client.model == "claude-sonnet-5-5"

    opus_client = AnthropicClient(model="claude-opus-5-5")
    assert opus_client.model == "claude-opus-5-5"

    # Must reject positional/keyword api_key injection
    with pytest.raises(TypeError):
        AnthropicClient(api_key="should-not-be-accepted")  # type: ignore[call-arg]

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(LLMError, match="ANTHROPIC_API_KEY"):
        default_client.complete([LLMMessage(role="user", content="hello")])

    # Even if env var is temporarily set, repr must never reveal it
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret-dummy-value")
    assert "sk-ant-secret-dummy-value" not in repr(default_client)


def test_translator_rejects_invalid_limits_and_enforces_max_iterations() -> None:
    mock = MockLLMClient(responses=["broken"])
    with pytest.raises(ValueError, match="max_iterations"):
        SelfHealingTranslator(mock, max_iterations=0)
    with pytest.raises(ValueError, match="llm_timeout_seconds"):
        SelfHealingTranslator(mock, llm_timeout_seconds=0)

    contract = load_contract(FEE_DIR / "contract.yaml")
    cobol_path = FEE_DIR / "fee_calc.cbl"
    inputs = InputGenerator(seed=42).generate(
        contract, count=30, cobol_source=cobol_path.read_text(encoding="utf-8")
    )
    buggy_java = (FEE_DIR / "FeeCalcBuggy.java").read_text(encoding="utf-8").replace(
        "FeeCalcBuggy", "FeeCalcMaxIter"
    )

    loop_mock = MockLLMClient(responses=[buggy_java] * 10)
    res = SelfHealingTranslator(loop_mock, max_iterations=3).translate_and_verify(
        contract=contract,
        cobol_path=cobol_path,
        inputs=inputs,
        class_name="FeeCalcMaxIter",
    )
    assert res.status == TranslationStatus.NEEDS_HUMAN
    assert len(res.iterations) == 3
    assert len(loop_mock.calls) == 3


def test_translator_enforces_llm_timeout_with_slow_mock() -> None:
    contract = load_contract(FEE_DIR / "contract.yaml")
    cobol_path = FEE_DIR / "fee_calc.cbl"
    inputs = InputGenerator(seed=42).generate(
        contract, count=10, cobol_source=cobol_path.read_text(encoding="utf-8")
    )

    # The mock blocks until released (at most 30 s). Without the 0.05 s timeout the
    # translator would wait at least that long, so a generous bound below still proves
    # the timeout fired, even on a loaded machine where compiling COBOL is slow.
    release = threading.Event()

    def _slow_responder(_msgs: list[LLMMessage], _attempt: int) -> str:
        release.wait(30.0)
        return "public class SlowGen {}"

    slow_mock = MockLLMClient(responder=_slow_responder)
    translator = SelfHealingTranslator(
        slow_mock,
        max_iterations=3,
        llm_timeout_seconds=0.05,
    )
    t0 = time.monotonic()
    res = translator.translate_and_verify(
        contract=contract,
        cobol_path=cobol_path,
        inputs=inputs,
        class_name="SlowGen",
    )
    elapsed = time.monotonic() - t0
    release.set()  # let the abandoned worker thread finish
    assert elapsed < 20.0
    assert res.status == TranslationStatus.COMPILE_FAILED
    assert len(res.iterations) == 1
    assert res.iterations[0].llm_error is not None
    assert "timed out" in res.iterations[0].llm_error.lower()


def test_repair_prompt_truncates_huge_counterexamples_and_compile_errors() -> None:
    huge_error = "error: " + ("X" * 5000)
    err_msgs = build_repair_prompt(
        previous_java="class Foo {}",
        compile_error=huge_error,
        report=None,
        shrunk_examples=[],
        max_error_chars=300,
    )
    assert "... [truncated]" in err_msgs[1].content
    assert "X" * 500 not in err_msgs[1].content

    huge_val = "A" * 1500
    shrunk = [
        ShrunkCounterexample(
            original_input={"F1": huge_val},
            minimal_input={"F1": huge_val},
            shrink_steps=1,
            expected_output={"OUT": Decimal("1.00")},
            actual_output={"OUT": Decimal("2.00")},
            field_diffs=[
                FieldDiff("OUT", Decimal("1.00"), Decimal("2.00"), "mismatch")
            ],
        )
    ]
    report = VerificationReport(
        module_name="m",
        total_cases=1,
        matched_cases=0,
        mismatched_cases=1,
        diffs=[],
    )
    ex_msgs = build_repair_prompt(
        previous_java="class Foo {}",
        compile_error=None,
        report=report,
        shrunk_examples=shrunk,
        max_example_chars=250,
    )
    assert "... [truncated]" in ex_msgs[1].content
    assert "A" * 500 not in ex_msgs[1].content
