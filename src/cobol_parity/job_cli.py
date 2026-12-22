"""`cobol-parity job ...`: verify unmodified batch programs from the command line.

* ``job check``     compile the program, run a few generated scenarios, print what happened
* ``job coverage``  generate scenarios until every reachable decision outcome has run
* ``job verify``    compare a Java translation with the COBOL program
"""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path
from typing import Any

from cobol_parity.cobol_structure import code_lines
from cobol_parity.codec import decode_native_record, encode_native_record
from cobol_parity.job_coverage import measure_job_coverage
from cobol_parity.jobs import (
    CobolJobRunner,
    DatasetSpec,
    JavaJobRunner,
    JobContract,
    JobEngine,
    JobReport,
    Scenario,
    decode_dataset,
    load_job_contract,
)
from cobol_parity.scenario_gen import ScenarioGenerator, guided_generation

_PROVIDED_CALLS = {"CEE3ABD"}


def add_job_parser(subparsers: Any) -> None:
    job = subparsers.add_parser("job", help="Verify an unmodified batch program that reads and writes datasets")
    actions = job.add_subparsers(dest="job_command", required=True)

    def common(name: str, help_text: str) -> argparse.ArgumentParser:
        p = actions.add_parser(name, help=help_text)
        p.add_argument("--contract", required=True, type=Path, help="Job contract YAML")
        p.add_argument("--seed", type=int, default=1, help="Seed for generated scenarios")
        p.add_argument("--report", type=Path, default=None, help="Also write the Markdown report to this file")
        return p

    check = common("check", "Compile the program and run a few scenarios; no Java needed")
    check.add_argument("--count", type=int, default=5, help="Number of generated scenarios to run")
    check.add_argument("--data", type=Path, default=None, help="Folder with your own input data (see verify)")

    coverage = common("coverage", "Generate scenarios until every reachable decision outcome has run")
    coverage.add_argument("--budget", type=int, default=500, help="Maximum number of scenarios")

    verify = common("verify", "Compare a Java translation with the COBOL program")
    verify.add_argument("--java", required=True, type=Path, help="Java translation: one file with a main method")
    verify.add_argument("--count", type=int, default=200, help="Number of generated scenarios")
    verify.add_argument(
        "--data", type=Path, default=None,
        help="Folder with your own input data, used as scenario 0: <DD>.txt (one record per line) "
             "or <DD>.dat (fixed-length records without separators)",
    )
    verify.add_argument(
        "--save-failures", type=Path, default=None,
        help="Write the first failing scenario of each cluster (input, expected, actual) to this folder",
    )


def run_job_command(args: argparse.Namespace) -> int:
    contract = load_job_contract(args.contract)
    problems = unsupported_features(contract)
    if problems:
        raise ValueError("This program uses features job mode does not support:\n  " + "\n  ".join(problems))
    unknown, undeclared = assign_mismatches(contract)
    if unknown:
        raise ValueError(
            f"No SELECT ... ASSIGN TO in {contract.source_path.name} matches these contract datasets: "
            f"{', '.join(unknown)}. Assigned but not in the contract: {', '.join(undeclared) or 'none'}"
        )
    text, ok = {"check": _check, "coverage": _coverage, "verify": _verify}[args.job_command](contract, args)
    print(text)
    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text, encoding="utf-8")
    return 0 if ok else 1


def unsupported_features(contract: JobContract) -> list[str]:
    """Things that would otherwise fail later with a confusing compiler or runtime error."""
    found = []
    source = contract.source_path.read_text(encoding="latin-1")
    for no, line in code_lines(source, "fixed"):
        if m := re.search(r"\bEXEC\s+(SQL|CICS|DLI)\b", line, re.IGNORECASE):
            found.append(f"line {no}: EXEC {m.group(1).upper()}")
        for name in re.findall(r"\bCALL\s+['\"]([^'\"]+)['\"]", line, re.IGNORECASE):
            if name.upper() not in _PROVIDED_CALLS:
                found.append(f"line {no}: CALL '{name}' (only the main program is compiled)")
    return found


def assign_mismatches(contract: JobContract) -> tuple[list[str], list[str]]:
    """(contract datasets the program never assigns, assigned names missing from the contract).

    A wrong DD name otherwise shows up only as a program that loops until the timeout.
    """
    source = contract.source_path.read_text(encoding="latin-1")
    text = " ".join(line for _, line in code_lines(source, "fixed"))
    # ASSIGN TO UT-S-ORDERS names the DD ORDERS.
    names = re.findall(r"\bASSIGN\s+(?:TO\s+)?(?:EXTERNAL\s+)?['\"]?([A-Z0-9@#$-]+)", text, re.IGNORECASE)
    assigned = {n.upper().rsplit("-", 1)[-1] for n in names}
    declared = {ds.dd_name for ds in contract.datasets}
    if not assigned:
        return [], []
    return sorted(declared - assigned), sorted(assigned - declared)


# --------------------------------------------------------------------------- #
# Input data supplied by the user
# --------------------------------------------------------------------------- #


def load_data_folder(contract: JobContract, folder: Path) -> tuple[Scenario, list[str]]:
    """Read one scenario from files named after the DD names.

    Records are decoded and later encoded again, so anything that does not survive
    that round trip is reported instead of being changed silently.
    """
    if not folder.is_dir():
        raise ValueError(f"--data folder not found: {folder}")
    scenario: Scenario = {}
    notes = []
    for ds in contract.datasets:
        if not ds.is_input:
            continue
        rows = []
        changed = []
        for no, raw in enumerate(_read_records(ds, folder), start=1):
            try:
                row = decode_native_record(ds.record, raw, sign_encoding=contract.sign_encoding)
                again = encode_native_record(ds.record, row, sign_encoding=contract.sign_encoding)
            except Exception as exc:  # noqa: BLE001 - name the record, whatever went wrong
                raise ValueError(f"{ds.dd_name} record {no} does not match {ds.record.name}: {exc}") from exc
            if again != raw:
                changed.append(no)
            rows.append(row)
        if changed:
            notes.append(
                f"{ds.dd_name}: {len(changed)} of {len(rows)} records are not reproduced byte for byte "
                f"(first: record {changed[0]}). FILLER content and non-standard number encodings are normalised."
            )
        scenario[ds.dd_name] = rows
    return scenario, notes


def _read_records(ds: DatasetSpec, folder: Path) -> list[bytes]:
    n = ds.record_length
    text, binary = folder / f"{ds.dd_name}.txt", folder / f"{ds.dd_name}.dat"
    if text.exists():
        records = []
        for no, line in enumerate(text.read_bytes().splitlines(), start=1):
            if not line:
                continue
            if len(line) > n:
                raise ValueError(f"{text} line {no} has {len(line)} bytes; the record length is {n}")
            records.append(line.ljust(n))
        return records
    if binary.exists():
        raw = binary.read_bytes()
        if len(raw) % n:
            raise ValueError(f"{binary} has {len(raw)} bytes, not a multiple of the record length {n}")
        return [raw[i : i + n] for i in range(0, len(raw), n)]
    raise ValueError(f"No data for {ds.dd_name}: expected {text} or {binary}")


def _scenarios(contract: JobContract, args: argparse.Namespace) -> tuple[list[Scenario], list[str]]:
    scenarios: list[Scenario] = []
    notes: list[str] = []
    if args.data is not None:
        own, notes = load_data_folder(contract, args.data)
        scenarios.append(own)
    scenarios += ScenarioGenerator(contract, seed=args.seed).scenarios(args.count)
    return scenarios, notes


def _notes(notes: list[str]) -> str:
    return "".join(f"\n> **Note.** {n}\n" for n in notes)


# --------------------------------------------------------------------------- #
# Actions
# --------------------------------------------------------------------------- #


def _check(contract: JobContract, args: argparse.Namespace) -> tuple[str, bool]:
    lines = [
        f"# Job check: {contract.name}",
        "",
        "| Dataset | Direction | Organization | Record | Length | Primary key (offset, length) |",
        "|---|---|---|---|---|---|",
    ]
    for ds in contract.datasets:
        key = f"{ds.primary_key.offset}, {ds.primary_key.length}" if ds.primary_key else "-"
        lines.append(
            f"| {ds.dd_name} | {ds.direction} | {ds.organization} | {ds.record.name} | {ds.record_length} | {key} |"
        )
    scenarios, notes = _scenarios(contract, args)
    lines += ["", "| Scenario | Input records | Result | Output records |", "|---|---|---|---|"]
    ok = True
    messages: list[str] = []
    with CobolJobRunner(contract) as runner:
        for i, scenario in enumerate(scenarios):
            res = runner.run(scenario)
            if res.timed_out:
                result, ok = "timed out", False
            elif res.abended:
                result = f"abend U{res.abend_code}"
            else:
                result = f"RC {res.return_code}"
                if res.return_code < 0:
                    result, ok = f"crashed (signal {-res.return_code})", False
            if "libcob: error" in res.stderr:
                ok = False
            for line in res.stderr.splitlines():
                if "libcob:" in line and line not in messages:
                    messages.append(line)
            ins = ", ".join(f"{dd} {len(rows)}" for dd, rows in scenario.items())
            outs = ", ".join(f"{dd} {len(recs)}" for dd, recs in res.outputs.items())
            lines.append(f"| {i} | {ins} | {result} | {outs} |")
            if res.timed_out:
                break
    _, undeclared = assign_mismatches(contract)
    if undeclared:
        notes.append(f"Assigned in the program but not in the contract: {', '.join(undeclared)}")
    if messages:
        lines += ["", "Runtime messages:", "", *(f"    {m}" for m in messages[:10])]
    return "\n".join(lines) + "\n" + _notes(notes), ok


def _coverage(contract: JobContract, args: argparse.Namespace) -> tuple[str, bool]:
    started = time.monotonic()
    generator = ScenarioGenerator(contract, seed=args.seed)
    result = guided_generation(contract, generator.scenario, budget=args.budget, patience=args.budget)
    report = measure_job_coverage(contract, result.corpus)
    progress = ", ".join(f"{n}→{c}" for n, c in result.history)
    header = (
        f"Generated {result.generated} scenarios (seed {args.seed}) in {time.monotonic() - started:.0f} s; "
        f"kept a corpus of {len(result.corpus)} that covers "
        f"{len(result.covered)}/{len(result.reachable)} reachable outcomes.\n\n"
        f"Progress (scenarios → outcomes covered): {progress}\n\n"
    )
    text = report.format_markdown().replace("\n\n", "\n\n" + header, 1)
    return text, not result.uncovered and not report.contradicted


def _verify(contract: JobContract, args: argparse.Namespace) -> tuple[str, bool]:
    scenarios, notes = _scenarios(contract, args)
    started = time.monotonic()
    with CobolJobRunner(contract) as legacy, JavaJobRunner(contract, args.java) as candidate:
        report = JobEngine(contract, legacy, candidate).verify(scenarios)
        elapsed = time.monotonic() - started
        if args.save_failures is not None and report.diffs:
            _save_failures(contract, report, scenarios, legacy, candidate, args.save_failures)
    text = report.format_markdown() + f"\nCandidate: `{args.java.name}` · seed {args.seed} · {elapsed:.0f}s\n"
    if args.data is not None:
        text += "\nScenario 0 is your own data; the others are generated.\n"
    return text + _notes(notes), report.passed


def _save_failures(
    contract: JobContract, report: JobReport, scenarios: list[Scenario],
    legacy: CobolJobRunner, candidate: JavaJobRunner, folder: Path,
) -> None:
    for index in sorted({example.scenario_index for _, _, example in report.clusters()}):
        scenario = scenarios[index]
        target = folder / f"scenario-{index}"
        for dd, rows in scenario.items():
            _write_json(target / "input" / f"{dd}.json", rows)
        for label, runner in (("expected", legacy), ("actual", candidate)):
            res = runner.run(scenario)
            for dd, recs in res.outputs.items():
                _write_json(target / label / f"{dd}.json", _readable(contract, dd, recs))
            (target / label / "job.txt").write_text(
                f"return code: {res.return_code}\nabend: {res.abend_code}\n\n{res.stdout}\n{res.stderr}",
                encoding="utf-8",
            )


def _readable(contract: JobContract, dd: str, recs: list[bytes]) -> list[Any]:
    out: list[Any] = []
    for rec in recs:
        try:
            out.append(decode_dataset(contract, dd, [rec])[0])
        except Exception:  # noqa: BLE001 - undecodable output is worth seeing as raw text
            out.append({"undecodable": rec.decode("latin-1")})
    return out


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, default=str) + "\n", encoding="utf-8")
