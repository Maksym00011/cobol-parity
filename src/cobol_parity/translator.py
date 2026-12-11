"""Self-healing LLM translation loop driven by differential verification and shrinking."""

from __future__ import annotations

import concurrent.futures
import tempfile
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from cobol_parity.contract import ModuleContract
from cobol_parity.engine import DifferentialEngine
from cobol_parity.gotchas import select_relevant_gotchas
from cobol_parity.llm.client import LLMClient, LLMError, LLMMessage, LLMResponse, LLMTimeoutError
from cobol_parity.llm.prompts import (
    build_initial_translation_prompt,
    build_repair_prompt,
    extract_java_code,
)
from cobol_parity.report import VerificationReport
from cobol_parity.runner import RunnerError
from cobol_parity.runners.gnucobol import GnuCobolRunner
from cobol_parity.runners.java import JavaRunner
from cobol_parity.shrinker import InputShrinker, ShrunkCounterexample


class TranslationStatus(str, Enum):
    """Terminal state of the self-healing translation loop."""

    VERIFIED = "VERIFIED"
    NEEDS_HUMAN = "NEEDS_HUMAN"
    COMPILE_FAILED = "COMPILE_FAILED"


@dataclass(frozen=True)
class IterationLog:
    """Telemetry for a single translation/repair attempt."""

    iteration: int
    java_source: str
    compile_error: str | None
    matched_cases: int
    total_cases: int
    mismatched_cases: int
    shrunk_examples: list[ShrunkCounterexample] = field(default_factory=list)
    llm_error: str | None = None


@dataclass(frozen=True)
class TranslationResult:
    """Final output of SelfHealingTranslator."""

    status: TranslationStatus
    class_name: str
    final_java_source: str
    final_report: VerificationReport | None
    iterations: list[IterationLog]


class SelfHealingTranslator:
    """Translates and iteratively repairs Java until 100% COBOL parity or max_iterations."""

    def __init__(
        self,
        llm_client: LLMClient,
        shrinker_enabled: bool = True,
        max_iterations: int = 5,
        llm_timeout_seconds: float | None = 90.0,
        max_prompt_example_chars: int = 400,
        max_compile_error_chars: int = 2000,
    ) -> None:
        if max_iterations < 1:
            raise ValueError(f"max_iterations must be >= 1, got {max_iterations}")
        if llm_timeout_seconds is not None and llm_timeout_seconds <= 0:
            raise ValueError(f"llm_timeout_seconds must be > 0, got {llm_timeout_seconds}")
        self.llm_client = llm_client
        self.shrinker_enabled = shrinker_enabled
        self.max_iterations = max_iterations
        self.llm_timeout_seconds = llm_timeout_seconds
        self.max_prompt_example_chars = max_prompt_example_chars
        self.max_compile_error_chars = max_compile_error_chars

    def _call_llm_with_timeout(self, messages: list[LLMMessage]) -> LLMResponse:
        if self.llm_timeout_seconds is None:
            return self.llm_client.complete(messages)

        executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        future = executor.submit(self.llm_client.complete, messages)
        try:
            return future.result(timeout=self.llm_timeout_seconds)
        except concurrent.futures.TimeoutError as exc:
            future.cancel()
            executor.shutdown(wait=False, cancel_futures=True)
            raise LLMTimeoutError(
                f"LLM call timed out after {self.llm_timeout_seconds}s"
            ) from exc
        else:
            executor.shutdown(wait=False)

    def translate_and_verify(
        self,
        contract: ModuleContract,
        cobol_path: Path,
        inputs: list[dict[str, Any]],
        class_name: str,
        initial_java_source: str | None = None,
    ) -> TranslationResult:
        cobol_file = Path(cobol_path).resolve()
        cobol_source = cobol_file.read_text(encoding="utf-8")
        copybook_source = (
            contract.copybook_path.read_text(encoding="utf-8")
            if contract.copybook_path and contract.copybook_path.exists()
            else None
        )
        gotchas = select_relevant_gotchas(contract, cobol_source)

        legacy_runner = GnuCobolRunner(source_path=cobol_file)
        try:
            oracle_outputs = legacy_runner.run_batch(contract, inputs)
            iterations: list[IterationLog] = []
            current_java = ""
            last_report: VerificationReport | None = None
            last_compile_err: str | None = None
            last_shrunk: list[ShrunkCounterexample] = []

            for step in range(1, self.max_iterations + 1):
                try:
                    if step == 1 and initial_java_source is not None:
                        current_java = initial_java_source
                    elif step == 1:
                        msgs = build_initial_translation_prompt(
                            contract, cobol_source, copybook_source, gotchas, class_name
                        )
                        current_java = extract_java_code(
                            self._call_llm_with_timeout(msgs).content
                        )
                    else:
                        msgs = build_repair_prompt(
                            current_java,
                            last_compile_err,
                            last_report,
                            last_shrunk,
                            max_example_chars=self.max_prompt_example_chars,
                            max_error_chars=self.max_compile_error_chars,
                        )
                        current_java = extract_java_code(
                            self._call_llm_with_timeout(msgs).content
                        )
                except (LLMTimeoutError, LLMError) as exc:
                    iterations.append(
                        IterationLog(
                            iteration=step,
                            java_source=current_java,
                            compile_error=last_compile_err,
                            matched_cases=last_report.matched_cases if last_report else 0,
                            total_cases=len(inputs),
                            mismatched_cases=(
                                last_report.mismatched_cases if last_report else len(inputs)
                            ),
                            llm_error=str(exc),
                        )
                    )
                    status = (
                        TranslationStatus.COMPILE_FAILED
                        if last_report is None
                        else TranslationStatus.NEEDS_HUMAN
                    )
                    return TranslationResult(
                        status=status,
                        class_name=class_name,
                        final_java_source=current_java,
                        final_report=last_report,
                        iterations=iterations,
                    )

                with tempfile.TemporaryDirectory(prefix="cobol_parity_heal_") as tmp:
                    java_path = Path(tmp) / f"{class_name}.java"
                    java_path.write_text(current_java, encoding="utf-8")
                    candidate_runner = JavaRunner(source_path=java_path, class_name=class_name)
                    try:
                        engine = DifferentialEngine(legacy_runner, candidate_runner)
                        report = engine.verify(
                            contract,
                            inputs,
                            precomputed_legacy=oracle_outputs,
                        )
                        last_report = report
                        last_compile_err = None
                    except RunnerError as exc:
                        last_compile_err = str(exc)
                        last_shrunk = []
                        iterations.append(
                            IterationLog(
                                iteration=step,
                                java_source=current_java,
                                compile_error=last_compile_err,
                                matched_cases=0,
                                total_cases=len(inputs),
                                mismatched_cases=len(inputs),
                            )
                        )
                        continue
                    finally:
                        candidate_runner.close()

                    if report.passed:
                        iterations.append(
                            IterationLog(
                                iteration=step,
                                java_source=current_java,
                                compile_error=None,
                                matched_cases=report.matched_cases,
                                total_cases=report.total_cases,
                                mismatched_cases=0,
                            )
                        )
                        return TranslationResult(
                            status=TranslationStatus.VERIFIED,
                            class_name=class_name,
                            final_java_source=current_java,
                            final_report=report,
                            iterations=iterations,
                        )

                    shrunk_examples: list[ShrunkCounterexample] = []
                    if self.shrinker_enabled and report.clusters:
                        shrinker = InputShrinker(legacy_runner, candidate_runner)
                        for cl in report.clusters[:3]:
                            shrunk_examples.append(
                                shrinker.shrink(
                                    contract,
                                    cl.sample_diff.input_data,
                                    target_fields=set(cl.fields),
                                )
                            )
                    last_shrunk = shrunk_examples
                    iterations.append(
                        IterationLog(
                            iteration=step,
                            java_source=current_java,
                            compile_error=None,
                            matched_cases=report.matched_cases,
                            total_cases=report.total_cases,
                            mismatched_cases=report.mismatched_cases,
                            shrunk_examples=shrunk_examples,
                        )
                    )

            status = (
                TranslationStatus.COMPILE_FAILED
                if last_report is None and last_compile_err is not None
                else TranslationStatus.NEEDS_HUMAN
            )
            return TranslationResult(
                status=status,
                class_name=class_name,
                final_java_source=current_java,
                final_report=last_report,
                iterations=iterations,
            )
        finally:
            legacy_runner.close()
