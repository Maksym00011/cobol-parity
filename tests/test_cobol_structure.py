from pathlib import Path

from cobol_parity.cobol_structure import (
    extract_decisions,
    load_decisions,
    outcome_counts,
    program_literals,
    statement_lines,
)

ROOT = Path(__file__).resolve().parents[1]
CBACT04C = ROOT / "examples" / "carddemo" / "cbact04c" / "CBACT04C.cbl"


def _program(body: list[str]) -> str:
    """Fixed-format program; procedure lines start at line 5."""
    head = [
        "       IDENTIFICATION DIVISION.",
        "       PROGRAM-ID. T.",
        "       DATA DIVISION.",
        "       PROCEDURE DIVISION.",
    ]
    return "\n".join(head + ["           " + b if b and not b.startswith("       ") else b for b in body]) + "\n"


def _shape(decisions):
    return [(d.line, d.kind, [(o.label, o.body_line) for o in d.outcomes]) for d in decisions]


def test_if_with_and_without_else():
    src = _program([
        "IF A = 1",            # 5
        "    MOVE 1 TO B",     # 6
        "ELSE",                # 7
        "    MOVE 2 TO B",     # 8
        "END-IF",              # 9
        "IF C = 1",            # 10
        "    MOVE 3 TO B.",    # 11
    ])
    assert _shape(extract_decisions(src)) == [
        (5, "IF", [("true", 6), ("false (ELSE)", 8)]),
        (10, "IF", [("true", 11), ("false (no ELSE)", None)]),
    ]


def test_evaluate_with_and_without_other():
    src = _program([
        "EVALUATE X",          # 5
        "  WHEN 1",            # 6
        "    MOVE 1 TO B",     # 7
        "  WHEN OTHER",        # 8
        "    MOVE 2 TO B",     # 9
        "END-EVALUATE",        # 10
        "EVALUATE TRUE",       # 11
        "  WHEN A > 1",        # 12
        "    MOVE 3 TO B",     # 13
        "END-EVALUATE.",       # 14
    ])
    shape = _shape(extract_decisions(src))
    assert [len(o) for _, _, o in shape] == [2, 2]
    assert shape[0][2][1] == ("WHEN OTHER", 9)
    assert shape[1][2][1] == ("no WHEN matched", None)


def test_conditional_phrases_and_nesting():
    src = _program([
        "READ F INTO R",       # 5
        "  INVALID KEY",       # 6
        "    MOVE 1 TO B",     # 7
        "  NOT INVALID KEY",   # 8
        "    IF B = 2",        # 9
        "       MOVE 2 TO B",  # 10
        "    END-IF",          # 11
        "END-READ",            # 12
        "COMPUTE X = Y * 2",   # 13
        "  ON SIZE ERROR",     # 14
        "    MOVE 9 TO B",     # 15
        "END-COMPUTE.",        # 16
    ])
    assert _shape(extract_decisions(src)) == [
        (5, "INVALID KEY", [("INVALID KEY", 7), ("NOT INVALID KEY", 9)]),
        (9, "IF", [("true", 10), ("false (no ELSE)", None)]),
        (13, "ON SIZE ERROR", [("ON SIZE ERROR", 15), ("NOT ON SIZE ERROR (implicit)", None)]),
    ]


def test_outcome_counts_derives_the_implicit_outcome():
    src = _program(["IF A = 1", "    MOVE 1 TO B", "END-IF."])
    (d,) = extract_decisions(src)
    assert outcome_counts(d, {5: 10, 6: 7}) == [("true", 7), ("false (no ELSE)", 3)]
    assert outcome_counts(d, {}) == [("true", 0), ("false (no ELSE)", 0)]


def test_cbact04c_structure():
    decisions = load_decisions(CBACT04C)
    assert len(decisions) == 46
    assert sum(len(d.outcomes) for d in decisions) == 92
    dead = next(d for d in decisions if d.line == 189)
    assert "END-OF-FILE = 'N'" in dead.text
    assert [o.label for o in dead.outcomes] == ["true", "false (ELSE)"]


def test_statement_lines_and_literals():
    src = CBACT04C.read_text(encoding="latin-1")
    lines = statement_lines(src)
    assert 189 in lines and len(lines) > 200
    strings, numbers = program_literals(src)
    assert "DEFAULT" in strings
    assert "10" in strings and "23" in strings  # file status codes the logic tests
    assert not any("ERROR" in s for s in strings)  # DISPLAY text is not a data literal
