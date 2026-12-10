"""Decision points of a COBOL PROCEDURE DIVISION, for outcome (branch) coverage.

The extractor is deliberately small: it tokenizes the procedure division and
tracks just enough structure to find, for every decision, the line of the first
statement of each outcome. Statement counts per line (GnuCOBOL -ftraceall) then tell how often
each outcome was taken:

* ``IF`` - THEN / ELSE (an IF without ELSE gets an implicit "false" outcome);
* ``EVALUATE`` - every WHEN (plus an implicit "no WHEN matched" without OTHER);
* conditional phrases - ``INVALID KEY``, ``AT END``, ``ON SIZE ERROR``,
  ``ON EXCEPTION``, ``ON OVERFLOW`` and their ``NOT`` forms.

Loops (``PERFORM UNTIL``) are covered by line coverage only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

VERBS = {
    "ACCEPT", "ADD", "ALTER", "CALL", "CANCEL", "CLOSE", "COMPUTE", "CONTINUE", "DELETE",
    "DISPLAY", "DIVIDE", "EVALUATE", "EXEC", "EXIT", "GO", "GOBACK", "IF", "INITIALIZE",
    "INSPECT", "MERGE", "MOVE", "MULTIPLY", "NEXT", "OPEN", "PERFORM", "READ", "RELEASE",
    "RETURN", "REWRITE", "SEARCH", "SET", "SORT", "START", "STOP", "STRING", "SUBTRACT",
    "UNSTRING", "WRITE",
}
PHRASED_VERBS = {
    "READ", "WRITE", "REWRITE", "DELETE", "START", "RETURN", "ADD", "SUBTRACT", "MULTIPLY",
    "DIVIDE", "COMPUTE", "CALL", "STRING", "UNSTRING",
}
_TOKEN_RE = re.compile(r"'[^']*'?|\"[^\"]*\"?|\d+\.\d+|[A-Za-z0-9][A-Za-z0-9-]*|\.(?=\s|$)|\S")


@dataclass
class Outcome:
    label: str
    body_line: int | None  # first statement of the outcome; None = implicit outcome


@dataclass
class Decision:
    line: int
    kind: str  # IF, EVALUATE, INVALID KEY, AT END, ...
    paragraph: str
    text: str
    outcomes: list[Outcome] = field(default_factory=list)


@dataclass
class _Token:
    text: str
    upper: str
    line: int


@dataclass
class _Frame:
    kind: str  # IF | EVALUATE | PHRASED
    decision: Decision | None = None
    waiting: Outcome | None = None  # outcome whose first statement is still unknown
    phrase_active: bool = False
    has_explicit_not: bool = False
    line: int = 0


def _code_lines(source: str, source_format: str) -> list[tuple[int, str]]:
    out = []
    for no, raw in enumerate(source.splitlines(), start=1):
        if source_format == "fixed":
            if len(raw) > 6 and raw[6] in "*/":
                continue
            out.append((no, raw[7:72] if len(raw) > 7 else ""))
        else:
            stripped = raw.split("*>", 1)[0]
            out.append((no, stripped))
    return out


def _procedure_tokens(source: str, source_format: str) -> tuple[list[_Token], dict[int, str], dict[int, str]]:
    tokens: list[_Token] = []
    paragraph_at: dict[int, str] = {}
    text_at: dict[int, str] = {}
    in_proc = False
    current_para = "(main)"
    for no, code in _code_lines(source, source_format):
        upper = code.upper()
        if not in_proc:
            if "PROCEDURE DIVISION" in upper:
                in_proc = True
            continue
        stripped = code.strip()
        text_at[no] = stripped
        # A paragraph header starts in area A and is a single name followed by a period.
        area_a = source_format != "fixed" or (code[:4].strip() != "")
        header = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9-]*)\s*\.", stripped)
        if area_a and header and header.group(1).upper() not in VERBS and header.group(1).upper() != "EXIT":
            current_para = header.group(1).upper()
            paragraph_at[no] = current_para
            continue
        paragraph_at[no] = current_para
        for m in _TOKEN_RE.finditer(code):
            text = m.group(0)
            tokens.append(_Token(text, text.upper(), no))
    return tokens, paragraph_at, text_at


def extract_decisions(source: str, source_format: str = "fixed") -> list[Decision]:
    tokens, paragraph_at, text_at = _procedure_tokens(source, source_format)
    decisions: list[Decision] = []
    stack: list[_Frame] = []

    def new_decision(line: int, kind: str) -> Decision:
        d = Decision(line=line, kind=kind, paragraph=paragraph_at.get(line, "?"), text=text_at.get(line, ""))
        decisions.append(d)
        return d

    def assign_statement(line: int) -> None:
        # The innermost frame waiting for its first statement gets this line.
        for frame in reversed(stack):
            if frame.waiting is not None:
                frame.waiting.body_line = line
                frame.waiting = None
            break

    def pop_until(kinds: set[str]) -> _Frame | None:
        while stack:
            frame = stack.pop()
            _finish(frame)
            if frame.kind in kinds:
                return frame
        return None

    def close_phrased_above(kinds: set[str]) -> None:
        while stack and stack[-1].kind not in kinds:
            _finish(stack.pop())

    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        up = tok.upper
        nxt = tokens[i + 1].upper if i + 1 < n else ""

        if up == "EXEC":  # embedded SQL/CICS: opaque statement
            assign_statement(tok.line)
            while i < n and tokens[i].upper != "END-EXEC":
                i += 1
            i += 1
            continue

        if up == ".":
            while stack:
                _finish(stack.pop())
            i += 1
            continue

        if up == "ELSE":
            close_phrased_above({"IF"})
            if stack and stack[-1].kind == "IF" and stack[-1].decision is not None:
                frame = stack[-1]
                outcome = Outcome("false (ELSE)", None)
                frame.decision.outcomes.append(outcome)
                frame.waiting = outcome
            i += 1
            continue

        if up == "END-IF":
            pop_until({"IF"})
            i += 1
            continue

        if up == "WHEN":
            close_phrased_above({"EVALUATE"})
            if stack and stack[-1].kind == "EVALUATE" and stack[-1].decision is not None:
                frame = stack[-1]
                # consecutive WHENs share one body
                if frame.waiting is not None:
                    frame.waiting.label += " / " + _when_label(tokens, i)
                else:
                    outcome = Outcome(_when_label(tokens, i), None)
                    frame.decision.outcomes.append(outcome)
                    frame.waiting = outcome
                    if nxt == "OTHER":
                        frame.has_explicit_not = True
            i += 1
            continue

        if up == "END-EVALUATE":
            pop_until({"EVALUATE"})
            i += 1
            continue

        phrase = _phrase_at(tokens, i)
        if phrase is not None:
            label, width, negated = phrase
            target = None
            for frame in reversed(stack):
                if frame.kind == "PHRASED":
                    target = frame
                    break
            if target is not None:
                # close any IF/EVALUATE opened inside the previous phrase body
                while stack and stack[-1] is not target:
                    _finish(stack.pop())
                if target.decision is None:
                    target.decision = new_decision(target.line, label.replace("NOT ", ""))
                outcome = Outcome(label, None)
                target.decision.outcomes.append(outcome)
                target.waiting = outcome
                target.phrase_active = True
                target.has_explicit_not = target.has_explicit_not or negated
            i += width
            continue

        if up.startswith("END-") and up not in {"END-PERFORM"}:
            for idx in range(len(stack) - 1, -1, -1):
                if stack[idx].kind == "PHRASED":
                    while len(stack) > idx:
                        _finish(stack.pop())
                    break
            i += 1
            continue

        if up in VERBS:
            # a verb right after a phrase-less statement ends that statement
            while stack and stack[-1].kind == "PHRASED" and not stack[-1].phrase_active:
                _finish(stack.pop())
            assign_statement(tok.line)
            if up == "IF":
                d = new_decision(tok.line, "IF")
                outcome = Outcome("true", None)
                d.outcomes.append(outcome)
                stack.append(_Frame("IF", decision=d, waiting=outcome))
            elif up == "EVALUATE":
                d = new_decision(tok.line, "EVALUATE")
                stack.append(_Frame("EVALUATE", decision=d))
            elif up in PHRASED_VERBS:
                stack.append(_Frame("PHRASED", line=tok.line))
            i += 1
            continue

        i += 1

    while stack:
        _finish(stack.pop())
    return [d for d in decisions if d.outcomes]


def _finish(frame: _Frame) -> None:
    d = frame.decision
    if d is None:
        return
    if frame.kind == "IF" and len(d.outcomes) == 1:
        d.outcomes.append(Outcome("false (no ELSE)", None))
    elif frame.kind == "EVALUATE" and not frame.has_explicit_not:
        d.outcomes.append(Outcome("no WHEN matched", None))
    elif frame.kind == "PHRASED" and not frame.has_explicit_not:
        base = d.outcomes[0].label
        d.outcomes.append(Outcome(f"NOT {base} (implicit)", None))


def _when_label(tokens: list[_Token], i: int) -> str:
    words = []
    j = i + 1
    while j < len(tokens) and tokens[j].upper not in VERBS and tokens[j].upper not in {"WHEN", "."}:
        words.append(tokens[j].text)
        j += 1
        if len(words) >= 6:
            words.append("…")
            break
    return "WHEN " + " ".join(words)


def _phrase_at(tokens: list[_Token], i: int) -> tuple[str, int, bool] | None:
    def word(k: int) -> str:
        return tokens[i + k].upper if i + k < len(tokens) else ""

    negated = word(0) == "NOT"
    k = 1 if negated else 0
    prefix = "NOT " if negated else ""
    if word(k) == "INVALID":
        return prefix + "INVALID KEY", k + (2 if word(k + 1) == "KEY" else 1), negated
    if word(k) == "AT" and word(k + 1) == "END":
        return prefix + "AT END", k + 2, negated
    if word(k) == "AT" and word(k + 1) == "END-OF-PAGE":
        return prefix + "AT END-OF-PAGE", k + 2, negated
    if word(k) == "ON" and word(k + 1) == "SIZE" and word(k + 2) == "ERROR":
        return prefix + "ON SIZE ERROR", k + 3, negated
    if word(k) == "SIZE" and word(k + 1) == "ERROR":
        return prefix + "ON SIZE ERROR", k + 2, negated
    if word(k) == "ON" and word(k + 1) in {"EXCEPTION", "OVERFLOW"}:
        return prefix + "ON " + word(k + 1), k + 2, negated
    if word(k) in {"EXCEPTION", "OVERFLOW"} and (negated or word(k - 1) != "ON"):
        return prefix + "ON " + word(k), k + 1, negated
    return None


# --------------------------------------------------------------------------- #
# Combining structure with line counts
# --------------------------------------------------------------------------- #


def outcome_counts(decision: Decision, hits: dict[int, int]) -> list[tuple[str, int | None]]:
    """Times each outcome was taken. ``hits`` = statements started per line; absent = 0.

    Two statements on one body line double its count, which can only make the
    implicit (subtracted) outcome look *less* covered - never falsely covered.

    An outcome is None (not measurable) when its first statement shares a line with
    another outcome or the decision itself and cannot be derived by subtraction.
    """
    total = hits.get(decision.line, 0)
    known: dict[int, int | None] = {}
    for idx, o in enumerate(decision.outcomes):
        if o.body_line is None or o.body_line == decision.line:
            known[idx] = None
        else:
            known[idx] = hits.get(o.body_line, 0)
    unknown = [idx for idx, v in known.items() if v is None]
    if len(unknown) == 1:
        rest = sum(v for idx, v in known.items() if v is not None)
        known[unknown[0]] = max(total - rest, 0)
    return [(o.label, known[idx]) for idx, o in enumerate(decision.outcomes)]


def statement_lines(source: str, source_format: str = "fixed") -> set[int]:
    """Lines of the PROCEDURE DIVISION on which at least one statement starts."""
    tokens, _, _ = _procedure_tokens(source, source_format)
    lines: set[int] = set()
    in_exec = False
    for tok in tokens:
        if in_exec:
            in_exec = tok.upper != "END-EXEC"
            continue
        if tok.upper in VERBS:
            lines.add(tok.line)
            in_exec = tok.upper == "EXEC"
    return lines


def program_literals(source: str, source_format: str = "fixed") -> tuple[set[str], set[str]]:
    """String and numeric literals the logic uses (MOVE/IF/WHEN...), not DISPLAY text."""
    tokens, _, _ = _procedure_tokens(source, source_format)
    strings: set[str] = set()
    numbers: set[str] = set()
    verb = ""
    for tok in tokens:
        if tok.upper in VERBS:
            verb = tok.upper
            continue
        if verb == "DISPLAY":
            continue
        if tok.text[:1] in "'\"" and len(tok.text) >= 2 and tok.text[-1] == tok.text[0]:
            strings.add(tok.text[1:-1])
        elif re.fullmatch(r"\d+(\.\d+)?", tok.text):
            numbers.add(tok.text)
    return strings, numbers


def load_decisions(path: Path, source_format: str = "fixed") -> list[Decision]:
    return extract_decisions(Path(path).read_text(encoding="latin-1"), source_format)
