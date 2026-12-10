"""Differential verification reporting in text, Markdown, and JSON formats."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from cobol_parity.comparator import CaseDiff

if TYPE_CHECKING:
    from cobol_parity.shrinker import ShrunkCounterexample
    from cobol_parity.waivers import WaivedDiff


def _json_safe(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    return value


@dataclass(frozen=True)
class DiffCluster:
    """Group of discrepancies sharing the same failing output field signature."""

    signature: str
    fields: list[str]
    count: int
    sample_diff: CaseDiff
    shrunk_example: ShrunkCounterexample | None = None


def cluster_diffs(diffs: list[CaseDiff]) -> list[DiffCluster]:
    """Cluster failing cases by sorted failing output field names."""
    grouped: dict[tuple[str, ...], list[CaseDiff]] = {}
    for diff in diffs:
        key = tuple(sorted({fd.field_name for fd in diff.field_diffs}))
        grouped.setdefault(key, []).append(diff)

    clusters: list[DiffCluster] = []
    for key, items in sorted(grouped.items(), key=lambda kv: -len(kv[1])):
        clusters.append(
            DiffCluster(
                signature=",".join(key),
                fields=list(key),
                count=len(items),
                sample_diff=items[0],
            )
        )
    return clusters


@dataclass(frozen=True)
class VerificationReport:
    """Summary and detailed mismatches from a differential verification run."""

    module_name: str
    total_cases: int
    matched_cases: int
    mismatched_cases: int
    diffs: list[CaseDiff]
    clusters: list[DiffCluster] = field(default_factory=list)
    waived_cases: int = 0
    waived_diffs: list[WaivedDiff] = field(default_factory=list)

    @property
    def match_rate(self) -> float:
        if self.total_cases == 0:
            return 1.0
        return self.matched_cases / self.total_cases

    @property
    def passed(self) -> bool:
        return self.mismatched_cases == 0

    def to_dict(self) -> dict[str, Any]:
        active_clusters = self.clusters or cluster_diffs(self.diffs)
        return {
            "module_name": self.module_name,
            "passed": self.passed,
            "total_cases": self.total_cases,
            "matched_cases": self.matched_cases,
            "mismatched_cases": self.mismatched_cases,
            "waived_cases": self.waived_cases,
            "match_rate": self.match_rate,
            "clusters": [
                {
                    "signature": c.signature,
                    "fields": c.fields,
                    "count": c.count,
                    "shrunk_input": (
                        _json_safe(c.shrunk_example.minimal_input)
                        if c.shrunk_example is not None
                        else None
                    ),
                }
                for c in active_clusters
            ],
            "waived_diffs": [
                {
                    "case_index": wd.case_index,
                    "waiver_id": wd.waiver_id,
                    "field_name": wd.field_diff.field_name,
                    "expected": _json_safe(wd.field_diff.expected),
                    "actual": _json_safe(wd.field_diff.actual),
                }
                for wd in self.waived_diffs
            ],
            "diffs": [
                {
                    "case_index": d.case_index,
                    "input": _json_safe(d.input_data),
                    "expected_output": _json_safe(d.expected_output),
                    "actual_output": _json_safe(d.actual_output),
                    "field_diffs": [
                        {
                            "field_name": fd.field_name,
                            "expected": _json_safe(fd.expected),
                            "actual": _json_safe(fd.actual),
                            "reason": fd.reason,
                        }
                        for fd in d.field_diffs
                    ],
                }
                for d in self.diffs
            ],
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent)

    def format_text(self, max_examples: int = 10) -> str:
        pct = self.match_rate * 100.0
        status = "PASS" if self.passed else "FAIL"
        waived_note = f" | {self.waived_cases} waived" if self.waived_cases else ""
        lines = [
            f"[{status}] Module: {self.module_name}",
            f"Cases: {self.total_cases} total | {self.matched_cases} matched | "
            f"{self.mismatched_cases} mismatched{waived_note} ({pct:.1f}% match)",
        ]
        if not self.diffs:
            return "\n".join(lines)

        active_clusters = self.clusters or cluster_diffs(self.diffs)
        lines.append(f"Discrepancy clusters ({len(active_clusters)}):")
        for cl in active_clusters:
            line = f"  * [{cl.signature}] {cl.count} cases"
            if cl.shrunk_example is not None:
                line += f" | minimal input={_json_safe(cl.shrunk_example.minimal_input)}"
            lines.append(line)

        lines.append("")
        shown = self.diffs[:max_examples]
        lines.append(f"Mismatches (showing {len(shown)} of {len(self.diffs)}):")
        for diff in shown:
            lines.append(f"  Case #{diff.case_index}: input={_json_safe(diff.input_data)}")
            for fd in diff.field_diffs:
                lines.append(
                    f"    - {fd.field_name}: expected={_json_safe(fd.expected)!r}, "
                    f"actual={_json_safe(fd.actual)!r} ({fd.reason})"
                )
        return "\n".join(lines)

    def format_markdown(self, max_examples: int = 10) -> str:
        pct = self.match_rate * 100.0
        status = "PASS" if self.passed else "FAIL"
        lines = [
            f"## Differential Verification Report: `{self.module_name}` ({status})",
            "",
            f"- **Total cases:** {self.total_cases}",
            f"- **Matched:** {self.matched_cases} ({pct:.2f}%)",
            f"- **Mismatched:** {self.mismatched_cases}",
            f"- **Waived:** {self.waived_cases}",
        ]
        active_clusters = self.clusters or cluster_diffs(self.diffs)
        if active_clusters:
            lines.extend(["", "### Discrepancy Clusters", "", "| Fields | Count | Minimal Reproducer |", "|---|---:|---|"])
            for cl in active_clusters:
                minimal = (
                    f"`{_json_safe(cl.shrunk_example.minimal_input)}`"
                    if cl.shrunk_example is not None
                    else "—"
                )
                lines.append(f"| `{cl.signature}` | {cl.count} | {minimal} |")

        if self.diffs:
            lines.extend(["", f"### Sample Mismatches (first {min(max_examples, len(self.diffs))})", ""])
            for diff in self.diffs[:max_examples]:
                lines.append(f"- **Case #{diff.case_index}**: `{_json_safe(diff.input_data)}`")
                for fd in diff.field_diffs:
                    lines.append(
                        f"  - `{fd.field_name}`: expected `{_json_safe(fd.expected)}`, "
                        f"actual `{_json_safe(fd.actual)}` ({fd.reason})"
                    )
        return "\n".join(lines)
