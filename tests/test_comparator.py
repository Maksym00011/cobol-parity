"""Tests for differential comparator and report formatting."""

import json
from decimal import Decimal

from cobol_parity.comparator import CaseDiff, compare_outputs
from cobol_parity.contract import CompareRule, FieldSpec, PicKind, RecordSpec
from cobol_parity.report import VerificationReport


def _make_record() -> RecordSpec:
    return RecordSpec(
        name="OUT-REC",
        fields=[
            FieldSpec("AMT", "9(5)V99", PicKind.UNSIGNED_DECIMAL, int_digits=5, frac_digits=2),
            FieldSpec("CODE", "X(4)", PicKind.ALPHANUMERIC, length=4),
        ],
    )


def test_compare_exact_and_one_cent_diff() -> None:
    spec = _make_record()
    rules = CompareRule()

    # Strict by default: trailing spaces are bytes in a fixed-width record.
    assert [d.field_name for d in compare_outputs(
        spec,
        {"AMT": Decimal("12.34"), "CODE": "OK  "},
        {"AMT": Decimal("12.34"), "CODE": "OK"},
        rules,
    )] == ["CODE"]
    assert compare_outputs(
        spec,
        {"AMT": Decimal("12.34"), "CODE": "OK  "},
        {"AMT": Decimal("12.34"), "CODE": "OK"},
        CompareRule(trim_strings=True),
    ) == []

    diffs = compare_outputs(
        spec,
        {"AMT": Decimal("12.34"), "CODE": "OK  "},
        {"AMT": Decimal("12.35"), "CODE": "OK  "},
        rules,
    )
    assert len(diffs) == 1
    assert diffs[0].field_name == "AMT"
    assert diffs[0].expected == Decimal("12.34")
    assert diffs[0].actual == Decimal("12.35")


def test_compare_rules_trim_tolerance_and_ignore() -> None:
    spec = _make_record()

    strict_str = CompareRule(trim_strings=False)
    diffs = compare_outputs(
        spec,
        {"AMT": Decimal("1.00"), "CODE": "OK  "},
        {"AMT": Decimal("1.00"), "CODE": "OK"},
        strict_str,
    )
    assert len(diffs) == 1
    assert diffs[0].field_name == "CODE"

    tol_rule = CompareRule(decimal_tolerance=Decimal("0.01"))
    assert compare_outputs(
        spec,
        {"AMT": Decimal("12.34"), "CODE": "OK"},
        {"AMT": Decimal("12.35"), "CODE": "OK"},
        tol_rule,
    ) == []

    ignore_rule = CompareRule(ignore_fields=["AMT"])
    assert compare_outputs(
        spec,
        {"AMT": Decimal("12.34"), "CODE": "OK"},
        {"AMT": Decimal("99.99"), "CODE": "OK"},
        ignore_rule,
    ) == []


def test_report_formatting_and_json() -> None:
    spec = _make_record()
    diffs = compare_outputs(
        spec,
        {"AMT": Decimal("0.49"), "CODE": "OK"},
        {"AMT": Decimal("0.50"), "CODE": "OK"},
        CompareRule(),
    )
    report = VerificationReport(
        module_name="fee_calc",
        total_cases=2,
        matched_cases=1,
        mismatched_cases=1,
        diffs=[
            CaseDiff(
                case_index=1,
                input_data={"REQ-AMOUNT": "33.33"},
                expected_output={"AMT": Decimal("0.49"), "CODE": "OK"},
                actual_output={"AMT": Decimal("0.50"), "CODE": "OK"},
                field_diffs=diffs,
            )
        ],
    )

    assert report.passed is False
    assert report.match_rate == 0.5

    text = report.format_text()
    assert "[FAIL] Module: fee_calc" in text
    assert "50.0% match" in text
    assert "AMT" in text

    parsed = json.loads(report.to_json())
    assert parsed["passed"] is False
    assert parsed["diffs"][0]["field_diffs"][0]["expected"] == "0.49"
    assert parsed["diffs"][0]["field_diffs"][0]["actual"] == "0.50"
