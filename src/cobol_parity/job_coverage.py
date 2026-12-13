"""Decision-outcome coverage of a legacy batch job over a set of scenarios.

Answers the question a reviewer asks after "all scenarios matched": *did the
scenarios actually exercise every path of the legacy program?*

Outcomes that cannot be reached through input data (file OPEN/CLOSE failures,
I/O errors) can be excluded in the contract, each with a stated reason:

    coverage:
      exclude:
        - paragraphs: ["0*-OPEN", "9*-CLOSE"]
          reason: needs I/O fault injection; not reachable through data
        - paragraph: 1050-UPDATE-ACCOUNT
          outcome: "false*"
          reason: REWRITE of a record just read cannot fail without an I/O fault
"""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass, field

from cobol_parity.cobol_structure import Decision, load_decisions, outcome_counts, statement_lines
from cobol_parity.jobs import CobolJobRunner, JobContract, Scenario


@dataclass(frozen=True)
class Exclusion:
    paragraphs: tuple[str, ...]
    outcome: str | None
    text: str | None
    reason: str
    line: int | None = None  # pin to one decision when the same text appears twice

    def matches(self, decision: Decision, label: str) -> bool:
        if self.line is not None and decision.line != self.line:
            return False
        if self.paragraphs and not any(fnmatch.fnmatch(decision.paragraph.upper(), p) for p in self.paragraphs):
            return False
        if self.outcome is not None and not fnmatch.fnmatch(label, self.outcome):
            return False
        if self.text is not None and self.text.upper() not in decision.text.upper():
            return False
        return True


def parse_exclusions(config: dict) -> list[Exclusion]:
    out = []
    for raw in config.get("exclude", []) or []:
        paras = raw.get("paragraphs") or ([raw["paragraph"]] if raw.get("paragraph") else [])
        out.append(
            Exclusion(
                paragraphs=tuple(str(p).upper() for p in paras),
                outcome=raw.get("outcome"),
                text=raw.get("text"),
                reason=str(raw.get("reason") or "no reason given"),
                line=int(raw["line"]) if raw.get("line") is not None else None,
            )
        )
    return out


@dataclass(frozen=True)
class OutcomeCoverage:
    decision: Decision
    label: str
    count: int | None
    excluded: str | None  # reason

    @property
    def location(self) -> str:
        return f"line {self.decision.line} ({self.decision.paragraph})"


@dataclass
class CoverageReport:
    program: str
    scenarios: int
    outcomes: list[OutcomeCoverage]
    executable_lines: int
    covered_lines: int
    uncovered_lines: list[int] = field(default_factory=list)

    @property
    def measured(self) -> list[OutcomeCoverage]:
        return [o for o in self.outcomes if o.excluded is None and o.count is not None]

    @property
    def covered(self) -> list[OutcomeCoverage]:
        return [o for o in self.measured if o.count and o.count > 0]

    @property
    def uncovered(self) -> list[OutcomeCoverage]:
        return [o for o in self.measured if not o.count]

    @property
    def excluded(self) -> list[OutcomeCoverage]:
        return [o for o in self.outcomes if o.excluded is not None]

    @property
    def contradicted(self) -> list[OutcomeCoverage]:
        """Excluded as unreachable, yet executed: the exclusion is wrong."""
        return [o for o in self.excluded if o.count]

    @property
    def unmeasurable(self) -> list[OutcomeCoverage]:
        return [o for o in self.outcomes if o.excluded is None and o.count is None]

    @property
    def outcome_pct(self) -> float:
        return 100.0 * len(self.covered) / len(self.measured) if self.measured else 100.0

    @property
    def line_pct(self) -> float:
        return 100.0 * self.covered_lines / self.executable_lines if self.executable_lines else 100.0

    def covered_keys(self) -> set[tuple[int, str]]:
        return {(o.decision.line, o.label) for o in self.covered}

    def format_markdown(self) -> str:
        lines = [
            f"# Legacy coverage: {self.program}",
            "",
            f"- Scenarios: **{self.scenarios}**",
            f"- Decision outcomes covered: **{len(self.covered)} / {len(self.measured)}** "
            f"({self.outcome_pct:.1f}%)",
            f"- Excluded with a stated reason: {len(self.excluded)}",
            f"- Procedure lines executed: {self.covered_lines} / {self.executable_lines} ({self.line_pct:.1f}%)",
        ]
        if self.unmeasurable:
            lines.append(f"- Not measurable from line counts: {len(self.unmeasurable)}")
        if self.contradicted:
            lines += ["", "## ⚠ Exclusions contradicted by execution", "",
                      "These outcomes are excluded as unreachable but were taken. Fix the exclusions.", "",
                      "| Where | Decision | Outcome | Times taken |", "|---|---|---|---|"]
            for o in self.contradicted:
                lines.append(f"| {o.location} | `{o.decision.text}` | {o.label} | {o.count} |")
        if self.uncovered:
            lines += ["", "## Not covered", "", "| Where | Decision | Outcome |", "|---|---|---|"]
            for o in self.uncovered:
                lines.append(f"| {o.location} | `{o.decision.text}` | {o.label} |")
        if self.excluded:
            lines += ["", "## Excluded", "", "| Where | Decision | Outcome | Reason |", "|---|---|---|---|"]
            for o in self.excluded:
                lines.append(f"| {o.location} | `{o.decision.text}` | {o.label} | {o.excluded} |")
        return "\n".join(lines) + "\n"


def build_report(
    contract: JobContract, hits: dict[int, int], scenarios: int, decisions: list[Decision] | None = None
) -> CoverageReport:
    decisions = decisions if decisions is not None else load_decisions(contract.source_path)
    exclusions = parse_exclusions(contract.coverage_config)
    outcomes: list[OutcomeCoverage] = []
    for d in decisions:
        for label, count in outcome_counts(d, hits):
            reason = next((e.reason for e in exclusions if e.matches(d, label)), None)
            outcomes.append(OutcomeCoverage(d, label, count, reason))
    stmt_lines = statement_lines(contract.source_path.read_text(encoding="latin-1"))
    return CoverageReport(
        program=contract.program_id,
        scenarios=scenarios,
        outcomes=outcomes,
        executable_lines=len(stmt_lines),
        covered_lines=sum(1 for ln in stmt_lines if hits.get(ln, 0) > 0),
        uncovered_lines=sorted(ln for ln in stmt_lines if hits.get(ln, 0) == 0),
    )


def measure_job_coverage(contract: JobContract, scenarios: list[Scenario]) -> CoverageReport:
    """Run the legacy program on every scenario with statement tracing (-ftraceall)."""
    with CobolJobRunner(contract, coverage=True) as runner:
        for scenario in scenarios:
            runner.run(scenario)
        return build_report(contract, runner.line_hits(), len(scenarios))
