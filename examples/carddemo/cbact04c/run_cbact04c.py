"""Verify a Java translation of the unmodified AWS CardDemo CBACT04C job.

Usage:
    .venv/bin/python examples/carddemo/cbact04c/run_cbact04c.py --candidate idiomatic --count 500
    .venv/bin/python examples/carddemo/cbact04c/run_cbact04c.py --candidate path/to/MyTranslation.java
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from cobol_parity.jobs import CobolJobRunner, JavaJobRunner, JobEngine, load_job_contract  # noqa: E402
from scenarios import random_scenarios, sample_scenario  # noqa: E402

CANDIDATES = {
    "faithful": HERE / "java" / "Cbact04c.java",
    "idiomatic": HERE / "java" / "Cbact04cIdiomatic.java",
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", default="faithful", help="faithful | idiomatic | path to a .java file")
    parser.add_argument("--count", type=int, default=200, help="number of generated scenarios")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--out", type=Path, default=None, help="write the Markdown report here")
    args = parser.parse_args()

    source = CANDIDATES.get(args.candidate, Path(args.candidate))
    contract = load_job_contract(HERE / "contract.yaml")
    scenarios = [sample_scenario(contract)] + random_scenarios(contract, args.count, seed=args.seed)

    started = time.monotonic()
    with CobolJobRunner(contract) as legacy, JavaJobRunner(contract, source) as candidate:
        report = JobEngine(contract, legacy, candidate).verify(scenarios)
    elapsed = time.monotonic() - started

    text = report.format_markdown() + f"\nCandidate: `{source.name}` · seed {args.seed} · {elapsed:.0f}s\n"
    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
