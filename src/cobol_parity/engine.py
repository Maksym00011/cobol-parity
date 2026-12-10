"""Differential verification orchestrator."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from cobol_parity.comparator import CaseDiff, FieldDiff, compare_outputs
from cobol_parity.contract import ModuleContract
from cobol_parity.report import DiffCluster, VerificationReport, cluster_diffs
from cobol_parity.runner import Runner
from cobol_parity.shrinker import InputShrinker
from cobol_parity.waivers import WaivedDiff, WaiverRule, match_waiver


class DifferentialEngine:
    """Runs identical inputs on legacy and candidate runners and compares outputs."""

    def __init__(self, legacy_runner: Runner, candidate_runner: Runner) -> None:
        self.legacy_runner = legacy_runner
        self.candidate_runner = candidate_runner

    def verify(
        self,
        contract: ModuleContract,
        inputs: list[dict[str, Any]],
        waivers: list[WaiverRule] | None = None,
        shrink_clusters: bool = False,
        max_shrink_clusters: int = 3,
        precomputed_legacy: list[dict[str, Any]] | None = None,
    ) -> VerificationReport:
        expected_outputs = (
            precomputed_legacy
            if precomputed_legacy is not None
            else self.legacy_runner.run_batch(contract, inputs)
        )
        actual_outputs = self.candidate_runner.run_batch(contract, inputs)

        if len(expected_outputs) != len(inputs) or len(actual_outputs) != len(inputs):
            raise RuntimeError(
                f"Runner output count mismatch: inputs={len(inputs)}, "
                f"legacy={len(expected_outputs)}, candidate={len(actual_outputs)}"
            )

        active_waivers = list(contract.waivers) + list(waivers or [])
        diffs: list[CaseDiff] = []
        waived_diffs: list[WaivedDiff] = []
        waived_case_indices: set[int] = set()

        for idx, (inp, exp, act) in enumerate(
            zip(inputs, expected_outputs, actual_outputs, strict=True)
        ):
            raw_field_diffs = compare_outputs(
                contract.output_record,
                exp,
                act,
                contract.compare_rules,
            )
            if not raw_field_diffs:
                continue

            unwaived: list[FieldDiff] = []
            for fd in raw_field_diffs:
                matched_rule = match_waiver(fd, inp, active_waivers) if active_waivers else None
                if matched_rule is not None:
                    waived_case_indices.add(idx)
                    waived_diffs.append(
                        WaivedDiff(case_index=idx, waiver_id=matched_rule.id, field_diff=fd)
                    )
                else:
                    unwaived.append(fd)

            if unwaived:
                diffs.append(
                    CaseDiff(
                        case_index=idx,
                        input_data=inp,
                        expected_output=exp,
                        actual_output=act,
                        field_diffs=unwaived,
                    )
                )

        clusters = cluster_diffs(diffs)
        if shrink_clusters and clusters:
            shrinker = InputShrinker(self.legacy_runner, self.candidate_runner)
            enriched: list[DiffCluster] = []
            for i, cl in enumerate(clusters):
                if i < max_shrink_clusters:
                    shrunk = shrinker.shrink(
                        contract,
                        cl.sample_diff.input_data,
                        target_fields=set(cl.fields),
                    )
                    enriched.append(replace(cl, shrunk_example=shrunk))
                else:
                    enriched.append(cl)
            clusters = enriched

        total = len(inputs)
        mismatched = len(diffs)
        matched = total - mismatched
        return VerificationReport(
            module_name=contract.name,
            total_cases=total,
            matched_cases=matched,
            mismatched_cases=mismatched,
            diffs=diffs,
            clusters=clusters,
            waived_cases=len(waived_case_indices),
            waived_diffs=waived_diffs,
        )
