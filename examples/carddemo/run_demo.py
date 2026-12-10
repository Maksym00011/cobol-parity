#!/usr/bin/env python3
"""End-to-end AWS CardDemo showcase: 100,000 inputs -> catch bug -> shrink -> heal -> certify."""

from __future__ import annotations

import argparse
import tempfile
import time
from pathlib import Path

from cobol_parity.certificate import build_certificate
from cobol_parity.contract import load_contract
from cobol_parity.coverage import measure_cobol_coverage
from cobol_parity.generator import InputGenerator
from cobol_parity.llm.client import MockLLMClient
from cobol_parity.mutation import run_mutation_suite
from cobol_parity.runners.gnucobol import GnuCobolRunner
from cobol_parity.translator import SelfHealingTranslator, TranslationStatus

CARDDEMO_INT_DIR = Path(__file__).resolve().parent / "int_calc"


def main() -> int:
    parser = argparse.ArgumentParser(description="Run CardDemo parity demo")
    parser.add_argument("--count", type=int, default=100_000, help="Number of generated inputs")
    parser.add_argument("--seed", type=int, default=42, help="Generator seed")
    parser.add_argument("--out-dir", type=Path, default=None, help="Directory for certificates")
    args = parser.parse_args()

    t0 = time.perf_counter()
    contract_path = CARDDEMO_INT_DIR / "contract.yaml"
    cobol_path = CARDDEMO_INT_DIR / "CARDINT.cbl"
    buggy_path = CARDDEMO_INT_DIR / "CardIntBuggy.java"
    good_path = CARDDEMO_INT_DIR / "CardIntGood.java"

    contract = load_contract(contract_path)
    cobol_src = cobol_path.read_text(encoding="utf-8")
    buggy_src = buggy_path.read_text(encoding="utf-8").replace("CardIntBuggy", "CardIntRepaired")
    good_src = good_path.read_text(encoding="utf-8").replace("CardIntGood", "CardIntRepaired")

    print(f"[1/5] Generating {args.count:,} inputs from CardDemo contract (seed={args.seed})...")
    inputs = InputGenerator(seed=args.seed).generate(
        contract, count=args.count, cobol_source=cobol_src
    )

    print("[2/5] Running self-healing verification loop (initial buggy translation -> repaired)...")
    llm = MockLLMClient(responses=[f"```java\n{good_src}\n```"])
    translator = SelfHealingTranslator(llm_client=llm, shrinker_enabled=True, max_iterations=3)
    result = translator.translate_and_verify(
        contract=contract,
        cobol_path=cobol_path,
        inputs=inputs,
        class_name="CardIntRepaired",
        initial_java_source=buggy_src,
    )

    first_iter = result.iterations[0]
    print(
        f"      Iteration 1 (buggy): {first_iter.matched_cases:,}/{first_iter.total_cases:,} matched, "
        f"{first_iter.mismatched_cases:,} mismatched"
    )
    if first_iter.shrunk_examples:
        ex = first_iter.shrunk_examples[0]
        print(
            f"      Shrunk counterexample ({ex.shrink_steps} steps): {ex.minimal_input} -> "
            f"{[(d.field_name, str(d.expected), str(d.actual)) for d in ex.field_diffs]}"
        )
    print(
        f"      Final status: {result.status.value} in {len(result.iterations)} iterations "
        f"({result.final_report.matched_cases:,}/{result.final_report.total_cases:,} matched)"
    )
    if result.status != TranslationStatus.VERIFIED or result.final_report is None:
        return 1

    print("[3/5] Measuring COBOL branch/line coverage via cobc --coverage + gcov...")
    coverage = measure_cobol_coverage(contract, cobol_path, inputs[:2000])
    print(
        f"      COBOL coverage: {coverage.covered_lines}/{coverage.total_lines} lines "
        f"({coverage.line_coverage_pct:.1f}%), uncovered branches: {len(coverage.uncovered_branches)}"
    )

    print("[4/5] Running Java mutation testing (BigDecimalMutator)...")
    legacy = GnuCobolRunner(source_path=cobol_path)
    try:
        sample_inputs = inputs[:2000]
        oracle = legacy.run_batch(contract, sample_inputs)
    finally:
        legacy.close()

    with tempfile.TemporaryDirectory(prefix="carddemo_mut_") as tmp:
        repaired_java = Path(tmp) / "CardIntRepaired.java"
        repaired_java.write_text(result.final_java_source, encoding="utf-8")
        mutation = run_mutation_suite(
            contract,
            repaired_java,
            sample_inputs,
            oracle,
            class_name="CardIntRepaired",
        )
        print(
            f"      Mutation score: {mutation.killed_mutants}/{mutation.total_mutants} killed "
            f"({mutation.mutation_score * 100:.1f}%)"
        )

        print("[5/5] Issuing module verification certificate...")
        cert = build_certificate(
            contract=contract,
            cobol_path=cobol_path,
            java_path=repaired_java,
            verification=result.final_report,
            contract_path=contract_path,
            coverage=coverage,
            mutation=mutation,
            seed=args.seed,
        )

    out_dir = args.out_dir or Path(tempfile.mkdtemp(prefix="carddemo_cert_"))
    out_dir.mkdir(parents=True, exist_ok=True)
    cert_md = out_dir / "certificate.md"
    cert_json = out_dir / "certificate.json"
    cert_md.write_text(cert.format_markdown(), encoding="utf-8")
    cert_json.write_text(cert.to_json(), encoding="utf-8")

    elapsed = time.perf_counter() - t0
    print(f"Done in {elapsed:.2f}s | Verdict: {cert.verdict}")
    print(f"Certificate MD:   {cert_md}")
    print(f"Certificate JSON: {cert_json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
