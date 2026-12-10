"""Module verification certificate generation (JSON and Markdown)."""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cobol_parity.contract import ModuleContract
from cobol_parity.coverage import CobolCoverageReport
from cobol_parity.mutation import MutationReport
from cobol_parity.report import VerificationReport
from cobol_parity.runners.java import _resolve_java_tools


def _sha256_file(path: Path | None) -> str:
    if path is None or not path.exists():
        return "n/a"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _detect_gnucobol_version() -> str:
    res = subprocess.run(["cobc", "--version"], capture_output=True, text=True, check=False)
    if res.returncode == 0 and res.stdout:
        return res.stdout.splitlines()[0].strip()
    return "unknown"


def _detect_java_version() -> str:
    try:
        javac_bin, _ = _resolve_java_tools()
        res = subprocess.run(
            [str(javac_bin), "-version"],
            capture_output=True,
            text=True,
            check=False,
        )
        out = (res.stdout or res.stderr).strip()
        return out.splitlines()[0] if out else "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


@dataclass(frozen=True)
class ModuleCertificate:
    """Auditable verification certificate summarizing parity, coverage, and mutations."""

    module_name: str
    program_id: str
    mode: str
    generated_at_utc: str
    seed: int | None
    cobol_sha256: str
    java_sha256: str
    contract_sha256: str
    gnucobol_version: str
    java_version: str
    verification: VerificationReport
    coverage: CobolCoverageReport | None = None
    mutation: MutationReport | None = None
    verdict: str = "CERTIFIED"

    def to_dict(self) -> dict[str, Any]:
        return {
            "module_name": self.module_name,
            "program_id": self.program_id,
            "mode": self.mode,
            "verdict": self.verdict,
            "generated_at_utc": self.generated_at_utc,
            "seed": self.seed,
            "artifacts": {
                "cobol_sha256": self.cobol_sha256,
                "java_sha256": self.java_sha256,
                "contract_sha256": self.contract_sha256,
            },
            "toolchain": {
                "gnucobol": self.gnucobol_version,
                "java": self.java_version,
            },
            "verification": self.verification.to_dict(),
            "coverage": (
                {
                    "total_lines": self.coverage.total_lines,
                    "covered_lines": self.coverage.covered_lines,
                    "line_coverage_pct": self.coverage.line_coverage_pct,
                    "uncovered_lines": self.coverage.uncovered_lines,
                    "uncovered_branches": [
                        {"line": ln, "text": txt} for ln, txt in self.coverage.uncovered_branches
                    ],
                }
                if self.coverage is not None
                else None
            ),
            "mutation": (
                {
                    "engine": self.mutation.engine,
                    "total_mutants": self.mutation.total_mutants,
                    "killed_mutants": self.mutation.killed_mutants,
                    "survived_mutants": self.mutation.survived_mutants,
                    "mutation_score": self.mutation.mutation_score,
                }
                if self.mutation is not None
                else None
            ),
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent)

    def format_markdown(self) -> str:
        lines = [
            f"# Module Verification Certificate: `{self.module_name}`",
            "",
            f"- **Verdict:** **{self.verdict}**",
            f"- **Program ID:** `{self.program_id}` (`{self.mode}`)",
            f"- **Generated (UTC):** {self.generated_at_utc}",
            f"- **Seed:** {self.seed if self.seed is not None else 'n/a'}",
            f"- **Toolchain:** {self.gnucobol_version} | {self.java_version}",
            f"- **COBOL SHA-256:** `{self.cobol_sha256[:16]}...`",
            f"- **Java SHA-256:** `{self.java_sha256[:16]}...`",
            "",
            self.verification.format_markdown(),
        ]
        if self.coverage is not None:
            lines.extend(
                [
                    "",
                    "## COBOL Coverage",
                    "",
                    f"- **Covered executable lines:** {self.coverage.covered_lines} / {self.coverage.total_lines} "
                    f"({self.coverage.line_coverage_pct:.1f}%)",
                    f"- **Uncovered branch lines:** {len(self.coverage.uncovered_branches)}",
                ]
            )
            for ln, txt in self.coverage.uncovered_branches:
                lines.append(f"  - Line {ln}: `{txt}`")

        if self.mutation is not None:
            lines.extend(
                [
                    "",
                    "## Java Mutation Testing",
                    "",
                    f"- **Engine:** {self.mutation.engine}",
                    f"- **Killed / Total:** {self.mutation.killed_mutants} / {self.mutation.total_mutants} "
                    f"({self.mutation.mutation_score * 100:.1f}%)",
                ]
            )
        return "\n".join(lines)


def build_certificate(
    contract: ModuleContract,
    cobol_path: Path,
    java_path: Path,
    verification: VerificationReport,
    contract_path: Path | None = None,
    coverage: CobolCoverageReport | None = None,
    mutation: MutationReport | None = None,
    seed: int | None = None,
) -> ModuleCertificate:
    """Assemble a ModuleCertificate from verification, coverage, and mutation reports."""
    verdict = "CERTIFIED" if verification.passed else "FAILED"
    return ModuleCertificate(
        module_name=contract.name,
        program_id=contract.program_id,
        mode=contract.mode.value,
        generated_at_utc=datetime.now(timezone.utc).isoformat(),
        seed=seed,
        cobol_sha256=_sha256_file(cobol_path),
        java_sha256=_sha256_file(java_path),
        contract_sha256=_sha256_file(contract_path),
        gnucobol_version=_detect_gnucobol_version(),
        java_version=_detect_java_version(),
        verification=verification,
        coverage=coverage,
        mutation=mutation,
        verdict=verdict,
    )
