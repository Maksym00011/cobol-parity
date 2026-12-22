"""Command-line interface for cobol-parity."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from cobol_parity.certificate import build_certificate
from cobol_parity.contract import load_contract
from cobol_parity.coverage import measure_cobol_coverage
from cobol_parity.engine import DifferentialEngine
from cobol_parity.generator import InputGenerator
from cobol_parity.job_cli import add_job_parser, run_job_command
from cobol_parity.llm.client import AnthropicClient, LLMClient, OpenAICompatibleClient
from cobol_parity.mutation import run_mutation_suite
from cobol_parity.runners.gnucobol import GnuCobolRunner
from cobol_parity.runners.java import JavaRunner
from cobol_parity.translator import SelfHealingTranslator, TranslationStatus
from cobol_parity.waivers import load_waivers


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cobol-parity",
        description="Differential verification engine for COBOL to Java migrations",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Stage 1: run on explicit input file
    run_parser = subparsers.add_parser(
        "run",
        help="Run differential verification between COBOL and Java on explicit inputs",
    )
    run_parser.add_argument("--contract", required=True, type=Path, help="Path to contract YAML")
    run_parser.add_argument("--cobol", required=True, type=Path, help="Path to COBOL source")
    run_parser.add_argument("--java", required=True, type=Path, help="Path to Java source")
    run_parser.add_argument("--inputs", required=True, type=Path, help="Path to JSON input array")
    run_parser.add_argument("--json", action="store_true", help="Output report as JSON")

    # Stage 4/5: independent audit mode (no LLM required)
    audit_parser = subparsers.add_parser(
        "audit",
        help="Audit any Java translation against COBOL with generated inputs, coverage, and mutation testing",
    )
    audit_parser.add_argument("--contract", required=True, type=Path, help="Path to contract YAML")
    audit_parser.add_argument("--cobol", required=True, type=Path, help="Path to COBOL source")
    audit_parser.add_argument("--java", required=True, type=Path, help="Path to Java source")
    audit_parser.add_argument("--count", type=int, default=500, help="Number of inputs to generate")
    audit_parser.add_argument("--seed", type=int, default=42, help="PRNG seed for generation")
    audit_parser.add_argument("--inputs", type=Path, default=None, help="Optional extra seed JSON array")
    audit_parser.add_argument("--waivers", type=Path, default=None, help="Optional waivers YAML")
    audit_parser.add_argument("--coverage", action="store_true", help="Measure COBOL gcov coverage")
    audit_parser.add_argument("--mutation", action="store_true", help="Run Java mutation testing")
    audit_parser.add_argument("--use-pitest", action="store_true", help="Also run PIT if mvn is installed")
    audit_parser.add_argument("--shrink", action="store_true", help="Shrink failing discrepancy clusters")
    audit_parser.add_argument("--cert-json", type=Path, default=None, help="Write JSON certificate path")
    audit_parser.add_argument("--cert-md", type=Path, default=None, help="Write Markdown certificate path")
    audit_parser.add_argument("--json", action="store_true", help="Print certificate JSON to stdout")

    # Batch jobs: unmodified programs with several datasets
    add_job_parser(subparsers)

    # Stage 5: self-healing LLM translation loop
    tr_parser = subparsers.add_parser(
        "translate",
        help="Translate COBOL to Java and iteratively repair until 100%% differential parity",
    )
    tr_parser.add_argument("--contract", required=True, type=Path, help="Path to contract YAML")
    tr_parser.add_argument("--cobol", required=True, type=Path, help="Path to COBOL source")
    tr_parser.add_argument("--class-name", required=True, help="Target Java class name")
    tr_parser.add_argument("--out-java", required=True, type=Path, help="Output Java source file path")
    tr_parser.add_argument("--provider", choices=["openai", "anthropic"], default="openai")
    tr_parser.add_argument("--model", default=None, help="LLM model name")
    tr_parser.add_argument("--base-url", default=None, help="Optional OpenAI-compatible base URL")
    tr_parser.add_argument("--count", type=int, default=500, help="Verification input count")
    tr_parser.add_argument("--seed", type=int, default=42, help="PRNG seed")
    tr_parser.add_argument("--max-iterations", type=int, default=5, help="Max self-healing rounds")
    return parser


def _make_llm_client(provider: str, model: str | None, base_url: str | None) -> LLMClient:
    if provider == "anthropic":
        return AnthropicClient(model=model or "claude-sonnet-4-20250514")
    return OpenAICompatibleClient(model=model or "gpt-4o-mini", base_url=base_url)


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "job":
            return run_job_command(args)

        if args.command == "run":
            contract = load_contract(args.contract)
            inputs = json.loads(args.inputs.read_text(encoding="utf-8"))
            if not isinstance(inputs, list):
                raise ValueError("Inputs JSON file must contain an array of objects")

            legacy = GnuCobolRunner(source_path=args.cobol)
            candidate = JavaRunner(source_path=args.java)
            try:
                report = DifferentialEngine(legacy, candidate).verify(contract, inputs)
            finally:
                legacy.close()
                candidate.close()

            print(report.to_json() if args.json else report.format_text())
            return 0 if report.passed else 1

        if args.command == "audit":
            contract = load_contract(args.contract)
            cobol_src = args.cobol.read_text(encoding="utf-8")
            seed_inputs = None
            if args.inputs is not None:
                seed_inputs = json.loads(args.inputs.read_text(encoding="utf-8"))
                if not isinstance(seed_inputs, list):
                    raise ValueError("Seed inputs JSON must contain an array of objects")

            waivers = load_waivers(args.waivers) if args.waivers is not None else None
            inputs = InputGenerator(seed=args.seed).generate(
                contract,
                count=args.count,
                cobol_source=cobol_src,
                seed_inputs=seed_inputs,
            )

            legacy = GnuCobolRunner(source_path=args.cobol)
            candidate = JavaRunner(source_path=args.java)
            try:
                oracle_outputs = legacy.run_batch(contract, inputs)
                report = DifferentialEngine(legacy, candidate).verify(
                    contract,
                    inputs,
                    waivers=waivers,
                    shrink_clusters=args.shrink,
                    precomputed_legacy=oracle_outputs,
                )
            finally:
                legacy.close()
                candidate.close()

            cov = (
                measure_cobol_coverage(contract, args.cobol, inputs)
                if args.coverage
                else None
            )
            mut = (
                run_mutation_suite(
                    contract,
                    args.java,
                    inputs,
                    oracle_outputs,
                    use_pitest=args.use_pitest,
                )
                if args.mutation
                else None
            )
            cert = build_certificate(
                contract=contract,
                cobol_path=args.cobol,
                java_path=args.java,
                verification=report,
                contract_path=args.contract,
                coverage=cov,
                mutation=mut,
                seed=args.seed,
            )

            if args.cert_json is not None:
                args.cert_json.parent.mkdir(parents=True, exist_ok=True)
                args.cert_json.write_text(cert.to_json(), encoding="utf-8")
            if args.cert_md is not None:
                args.cert_md.parent.mkdir(parents=True, exist_ok=True)
                args.cert_md.write_text(cert.format_markdown(), encoding="utf-8")

            if args.json:
                print(cert.to_json())
            else:
                print(cert.format_markdown())
            return 0 if report.passed else 1

        if args.command == "translate":
            contract = load_contract(args.contract)
            cobol_src = args.cobol.read_text(encoding="utf-8")
            inputs = InputGenerator(seed=args.seed).generate(
                contract, count=args.count, cobol_source=cobol_src
            )
            client = _make_llm_client(args.provider, args.model, args.base_url)
            result = SelfHealingTranslator(
                llm_client=client,
                max_iterations=args.max_iterations,
            ).translate_and_verify(
                contract=contract,
                cobol_path=args.cobol,
                inputs=inputs,
                class_name=args.class_name,
            )
            args.out_java.parent.mkdir(parents=True, exist_ok=True)
            args.out_java.write_text(result.final_java_source, encoding="utf-8")
            print(f"Status: {result.status.value} ({len(result.iterations)} iterations)")
            if result.final_report is not None:
                print(result.final_report.format_text())
            return 0 if result.status == TranslationStatus.VERIFIED else 1

    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
