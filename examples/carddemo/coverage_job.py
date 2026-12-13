"""Coverage-guided scenario generation for a CardDemo job, using only its contract.

    .venv/bin/python examples/carddemo/coverage_job.py cbact04c --budget 500 \
        --out docs/results/cbact04c-coverage.md
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from cobol_parity.job_coverage import measure_job_coverage
from cobol_parity.jobs import load_job_contract
from cobol_parity.scenario_gen import ScenarioGenerator, guided_generation

HERE = Path(__file__).resolve().parent


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("case", help="example folder under examples/carddemo, e.g. cbact04c")
    ap.add_argument("--budget", type=int, default=500, help="max scenarios to generate")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", type=Path, help="write the Markdown report here")
    args = ap.parse_args()

    contract = load_job_contract(HERE / args.case / "contract.yaml")
    gen = ScenarioGenerator(contract, seed=args.seed)
    started = time.monotonic()
    result = guided_generation(contract, gen.scenario, budget=args.budget, patience=args.budget)
    report = measure_job_coverage(contract, result.corpus)
    elapsed = time.monotonic() - started

    progress = ", ".join(f"{n}→{c}" for n, c in result.history)
    header = (
        f"Generated {result.generated} scenarios (seed {args.seed}) in {elapsed:.0f} s; "
        f"kept a corpus of {len(result.corpus)} that covers "
        f"{len(result.covered)}/{len(result.reachable)} reachable outcomes.\n\n"
        f"Progress (scenarios → outcomes covered): {progress}\n\n"
    )
    text = report.format_markdown().replace("\n\n", "\n\n" + header, 1)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
        print(f"report written to {args.out}")
    else:
        print(text)
    return 0 if not result.uncovered and not report.contradicted else 1


if __name__ == "__main__":
    raise SystemExit(main())
