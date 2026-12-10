"""COBOL line and branch coverage measurement via GnuCOBOL --coverage and gcov."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cobol_parity.codec import encode_record
from cobol_parity.contract import ExecutionMode, ModuleContract
from cobol_parity.runner import RunnerError
from cobol_parity.runners.gnucobol import _build_subprogram_harness, _write_native_file

_GCOV_LINE_RE = re.compile(r"^\s*([^:]+):\s*(\d+):(.*)$")
_BRANCH_KEYWORD_RE = re.compile(r"\b(IF|ELSE|WHEN|EVALUATE|PERFORM)\b", re.IGNORECASE)


@dataclass(frozen=True)
class CobolCoverageReport:
    """Line and branch coverage summary for a COBOL source file."""

    source_path: Path
    total_lines: int
    covered_lines: int
    line_coverage_pct: float
    uncovered_lines: list[int]
    uncovered_branches: list[tuple[int, str]]
    line_hits: dict[int, int]


def parse_gcov_report(gcov_text: str, source_path: Path) -> CobolCoverageReport:
    """Parse a `<file>.cbl.gcov` report into CobolCoverageReport."""
    line_hits: dict[int, int] = {}
    uncovered_lines: list[int] = []
    uncovered_branches: list[tuple[int, str]] = []
    in_procedure = False

    for raw_line in gcov_text.splitlines():
        m = _GCOV_LINE_RE.match(raw_line)
        if not m:
            continue
        count_str = m.group(1).strip()
        line_no = int(m.group(2))
        code = m.group(3)
        if line_no == 0:
            continue

        if "PROCEDURE DIVISION" in code.upper():
            in_procedure = True

        if count_str == "-":
            continue

        # Focus line/branch tracking on PROCEDURE DIVISION when present
        if not in_procedure:
            continue

        if count_str.startswith("#") or count_str == "0":
            hits = 0
            uncovered_lines.append(line_no)
            stripped_code = code[6:].strip() if len(code) > 6 else code.strip()
            if _BRANCH_KEYWORD_RE.search(stripped_code):
                uncovered_branches.append((line_no, stripped_code))
        else:
            hits = int(count_str.rstrip("*"))

        line_hits[line_no] = hits

    # Also detect uncovered statements immediately inside IF/ELSE/WHEN blocks:
    # if a conditional header line ran >0 times, its body lines that stayed at 0
    # indicate untaken branches even if the body line itself is MOVE/COMPUTE.
    if line_hits:
        raw_lines_by_no: dict[int, str] = {}
        for raw_line in gcov_text.splitlines():
            m = _GCOV_LINE_RE.match(raw_line)
            if m and int(m.group(2)) > 0:
                raw_lines_by_no[int(m.group(2))] = m.group(3)

        known_branch_lines = {ln for ln, _ in uncovered_branches}
        lines_sorted = sorted(line_hits.keys())
        for idx, ln in enumerate(lines_sorted):
            if line_hits[ln] == 0 and ln not in known_branch_lines and idx > 0:
                prev_ln = lines_sorted[idx - 1]
                prev_code = raw_lines_by_no.get(prev_ln, "")
                if _BRANCH_KEYWORD_RE.search(prev_code) and line_hits.get(prev_ln, 0) > 0:
                    cur_code = raw_lines_by_no.get(ln, "")
                    stripped = cur_code[6:].strip() if len(cur_code) > 6 else cur_code.strip()
                    uncovered_branches.append((ln, f"untaken branch body: {stripped}"))

    total = len(line_hits)
    covered = sum(1 for v in line_hits.values() if v > 0)
    pct = (covered / total * 100.0) if total > 0 else 100.0

    return CobolCoverageReport(
        source_path=source_path,
        total_lines=total,
        covered_lines=covered,
        line_coverage_pct=pct,
        uncovered_lines=sorted(uncovered_lines),
        uncovered_branches=sorted(uncovered_branches, key=lambda x: x[0]),
        line_hits=line_hits,
    )


def measure_cobol_coverage(
    contract: ModuleContract,
    cobol_source: Path,
    inputs: list[dict[str, Any]],
    dialect: str = "ibm",
    cobc_path: str = "cobc",
) -> CobolCoverageReport:
    """Compile COBOL with --coverage, execute inputs, and parse gcov output."""
    src_path = Path(cobol_source).resolve()
    if not src_path.exists():
        raise RunnerError(f"COBOL source not found: {src_path}")

    cobc_bin = shutil.which(cobc_path)
    gcov_bin = shutil.which("gcov")
    if cobc_bin is None:
        raise RunnerError(f"GnuCOBOL compiler not found: {cobc_path!r}")
    if gcov_bin is None:
        raise RunnerError("gcov tool not found on PATH")

    with tempfile.TemporaryDirectory(prefix="cobol_parity_cov_") as tmp:
        workdir = Path(tmp)
        local_src = workdir / src_path.name
        shutil.copy2(src_path, local_src)

        include_dirs: list[Path] = []
        for cpy in contract.copybook_paths:
            include_dirs.append(cpy.parent)
        if contract.copybook_path is not None:
            include_dirs.append(contract.copybook_path.parent)
        include_dirs.append(src_path.parent)

        inc_flags: list[str] = []
        seen: set[Path] = set()
        for d in include_dirs:
            if d not in seen:
                seen.add(d)
                inc_flags.extend(["-I", str(d)])

        fmt_flags = ["-free"] if contract.source_format == "free" else []
        bin_path = workdir / "cov_runner"

        cmd = [
            cobc_bin,
            "-x",
            "--coverage",
            f"-std={dialect}",
            "-ext",
            "cpy",
            *fmt_flags,
            *inc_flags,
        ]
        if contract.mode == ExecutionMode.SUBPROGRAM:
            harness_path = workdir / "PARITY-HARNESS.cbl"
            harness_path.write_text(_build_subprogram_harness(contract), encoding="utf-8")
            cmd.extend([str(harness_path), str(local_src), "-o", str(bin_path)])
        else:
            cmd.extend([str(local_src), "-o", str(bin_path)])

        comp = subprocess.run(cmd, cwd=workdir, capture_output=True, text=True, check=False)
        if comp.returncode != 0:
            raise RunnerError(
                f"Coverage compilation failed:\n{comp.stdout}\n{comp.stderr}"
            )

        env = os.environ.copy()
        env["COB_DISPLAY_SIGN"] = "EBCDIC" if contract.sign_encoding == "ebcdic" else "ASCII"
        if contract.mode == ExecutionMode.SUBPROGRAM:
            in_lines = [encode_record(contract.input_record, row) for row in inputs]
            (workdir / "in.dat").write_text("\n".join(in_lines) + ("\n" if in_lines else ""), encoding="utf-8")
        else:
            if not contract.input_files or not contract.output_files:
                raise RunnerError("FILE_IO contract must declare input_files and output_files")
            primary_in = contract.input_files[0]
            _write_native_file(workdir / f"{primary_in.dd_name}.in", primary_in, inputs, contract.sign_encoding)
            env[f"DD_{primary_in.dd_name}"] = str(workdir / f"{primary_in.dd_name}.in")
            for extra_in in contract.input_files[1:]:
                _write_native_file(workdir / f"{extra_in.dd_name}.in", extra_in, [], contract.sign_encoding)
                env[f"DD_{extra_in.dd_name}"] = str(workdir / f"{extra_in.dd_name}.in")
            for out_fb in contract.output_files:
                env[f"DD_{out_fb.dd_name}"] = str(workdir / f"{out_fb.dd_name}.out")

        if inputs:
            run_res = subprocess.run(
                [str(bin_path)],
                cwd=workdir,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            if run_res.returncode != 0:
                raise RunnerError(
                    f"Coverage execution failed:\n{run_res.stdout}\n{run_res.stderr}"
                )

        gcno_path = workdir / f"{local_src.stem}.gcno"
        if not gcno_path.exists():
            gcno_candidates = list(workdir.glob("*.gcno"))
            if not gcno_candidates:
                raise RunnerError("cobc --coverage did not emit any .gcno file")
            gcno_path = gcno_candidates[0]

        gcov_res = subprocess.run(
            [gcov_bin, str(gcno_path)],
            cwd=workdir,
            capture_output=True,
            text=True,
            check=False,
        )
        if gcov_res.returncode != 0:
            raise RunnerError(f"gcov failed:\n{gcov_res.stdout}\n{gcov_res.stderr}")

        cbl_gcov = workdir / f"{local_src.name}.gcov"
        if not cbl_gcov.exists():
            matches = list(workdir.glob("*.cbl.gcov")) + list(workdir.glob("*.cob.gcov"))
            if not matches:
                raise RunnerError(f"gcov did not produce {local_src.name}.gcov")
            cbl_gcov = matches[0]

        return parse_gcov_report(cbl_gcov.read_text(encoding="utf-8"), src_path)
