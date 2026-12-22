"""Parser for COBOL copybooks and PIC clauses."""

from __future__ import annotations

import re
from dataclasses import dataclass

from cobol_parity.contract import FieldSpec, PicKind, RecordSpec, SignMode, UsageKind


class UnsupportedCobolFeatureError(ValueError):
    """Raised when a copybook uses unsupported COBOL features."""


@dataclass(frozen=True)
class PicInfo:
    """Normalized metadata extracted from a COBOL PIC clause."""

    pic: str
    kind: PicKind
    int_digits: int = 0
    frac_digits: int = 0
    length: int = 0
    signed: bool = False


_PIC_PREFIX_RE = re.compile(r"^(?:PIC(?:TURE)?(?:\s+IS)?\s+)", re.IGNORECASE)
_ALPHA_PIC_RE = re.compile(r"^(?:[XA](?:\((\d+)\))?)+$", re.IGNORECASE)
_ALPHA_TOKEN_RE = re.compile(r"[XA](?:\((\d+)\))?", re.IGNORECASE)
_NUM_PIC_RE = re.compile(
    r"^(S)?((?:9(?:\(\d+\))?)*)(?:V((?:9(?:\(\d+\))?)+))?$",
    re.IGNORECASE,
)
_NINE_TOKEN_RE = re.compile(r"9(?:\((\d+)\))?")

_UNSUPPORTED_CLAUSE_RE = re.compile(
    r"\b(COMP-1|COMP-2|COMPUTATIONAL-1|COMPUTATIONAL-2|INDEXED\s+BY|POINTER|PROCEDURE-POINTER)\b",
    re.IGNORECASE,
)
_STAGE2_COMP3_RE = re.compile(
    r"\b(COMP-3|COMPUTATIONAL-3|PACKED-DECIMAL)\b",
    re.IGNORECASE,
)
_STAGE2_BINARY_RE = re.compile(
    r"\b(COMP-4|COMP-5|COMP|COMPUTATIONAL-4|COMPUTATIONAL-5|COMPUTATIONAL|BINARY)\b",
    re.IGNORECASE,
)
_USAGE_RE = re.compile(r"\bUSAGE(?:\s+IS)?\s+([A-Z0-9-]+)\b", re.IGNORECASE)
_REDEFINES_RE = re.compile(r"\bREDEFINES\s+([A-Z0-9-]+)\b", re.IGNORECASE)
_OCCURS_RE = re.compile(r"\bOCCURS\s+(\d+)(?:\s+TIMES)?\b", re.IGNORECASE)
_SIGN_SEPARATE_RE = re.compile(
    r"\bSIGN(?:\s+IS)?\s+(LEADING|TRAILING)\s+SEPARATE(?:\s+CHARACTER)?\b",
    re.IGNORECASE,
)

_DECL_NAMED_RE = re.compile(r"^(\d{2})\s+([A-Z0-9-]+)(?:\s+(.*))?$", re.IGNORECASE | re.DOTALL)
_DECL_ANON_RE = re.compile(
    r"^(\d{2})\s+((?:PIC(?:TURE)?|VALUE|OCCURS|REDEFINES|USAGE|SIGN)(?=\s|$).*)$",
    re.IGNORECASE | re.DOTALL,
)
_PIC_EXTRACT_RE = re.compile(r"\bPIC(?:TURE)?(?:\s+IS)?\s+([^\s.]+)", re.IGNORECASE)
_QUOTED_LITERAL_RE = re.compile(r"'[^']*'|\"[^\"]*\"")


def _count_nines(segment: str) -> int:
    total = 0
    for match in _NINE_TOKEN_RE.finditer(segment):
        count_str = match.group(1)
        count = int(count_str) if count_str is not None else 1
        if count <= 0:
            raise ValueError(f"PIC digit repeat count must be positive: {segment!r}")
        total += count
    return total


def parse_pic(pic_raw: str) -> PicInfo:
    """Parse a COBOL PIC clause (9, S9, 9V9, S9V9, X, A)."""
    cleaned = pic_raw.strip()
    cleaned = _PIC_PREFIX_RE.sub("", cleaned).rstrip(".").strip()
    if not cleaned:
        raise ValueError("Empty PIC clause")

    upper = cleaned.upper()

    if _ALPHA_PIC_RE.match(upper):
        length = 0
        for match in _ALPHA_TOKEN_RE.finditer(upper):
            count_str = match.group(1)
            count = int(count_str) if count_str is not None else 1
            if count <= 0:
                raise ValueError(f"PIC X/A repeat count must be positive: {pic_raw!r}")
            length += count
        return PicInfo(pic=upper, kind=PicKind.ALPHANUMERIC, length=length)

    num_match = _NUM_PIC_RE.match(upper)
    if num_match:
        sign_tok, int_seg, frac_seg = num_match.groups()
        int_digits = _count_nines(int_seg or "")
        frac_digits = _count_nines(frac_seg or "")
        if int_digits + frac_digits == 0:
            raise ValueError(f"Numeric PIC must contain at least one '9': {pic_raw!r}")
        signed = sign_tok is not None
        if frac_digits > 0:
            kind = PicKind.SIGNED_DECIMAL if signed else PicKind.UNSIGNED_DECIMAL
        else:
            kind = PicKind.SIGNED_INT if signed else PicKind.UNSIGNED_INT
        return PicInfo(
            pic=upper,
            kind=kind,
            int_digits=int_digits,
            frac_digits=frac_digits,
            signed=signed,
        )

    raise UnsupportedCobolFeatureError(f"Unsupported PIC clause: {pic_raw!r}")


def _strip_comments_and_margins(text: str, source_format: str) -> str:
    """Normalize fixed-format or free-format COBOL copybook text."""
    lines: list[str] = []
    for raw_line in text.splitlines():
        if source_format == "fixed":
            if len(raw_line) < 7:
                continue
            indicator = raw_line[6]
            if indicator in ("*", "/"):
                continue
            if indicator == "-":
                raise UnsupportedCobolFeatureError(
                    "Fixed-format continuation lines ('-') are not supported"
                )
            content = raw_line[7:72]
        else:
            content = raw_line.split("*>", 1)[0]
        stripped = content.strip()
        if stripped:
            lines.append(stripped)
    return " ".join(lines)


def _split_cobol_statements(normalized: str) -> list[str]:
    """Split COBOL declarations on statement-ending periods outside string literals."""
    statements: list[str] = []
    buf: list[str] = []
    in_quote: str | None = None

    for ch in normalized:
        if in_quote is not None:
            buf.append(ch)
            if ch == in_quote:
                in_quote = None
            continue

        if ch in ("'", '"'):
            in_quote = ch
            buf.append(ch)
        elif ch == ".":
            stmt = "".join(buf).strip()
            if stmt:
                statements.append(stmt)
            buf = []
        else:
            buf.append(ch)

    tail = "".join(buf).strip()
    if tail:
        statements.append(tail)
    return statements


def _detect_usage(stmt_no_literals: str) -> UsageKind:
    if _STAGE2_COMP3_RE.search(stmt_no_literals):
        return UsageKind.COMP_3
    if _STAGE2_BINARY_RE.search(stmt_no_literals):
        return UsageKind.BINARY
    usage_match = _USAGE_RE.search(stmt_no_literals)
    if usage_match:
        tok = usage_match.group(1).upper()
        if tok == "DISPLAY":
            return UsageKind.DISPLAY
        if tok in {"COMP-3", "COMPUTATIONAL-3", "PACKED-DECIMAL"}:
            return UsageKind.COMP_3
        if tok in {"COMP", "COMP-4", "COMP-5", "COMPUTATIONAL", "COMPUTATIONAL-4", "COMPUTATIONAL-5", "BINARY"}:
            return UsageKind.BINARY
        raise UnsupportedCobolFeatureError(
            f"Unsupported USAGE {tok!r} in statement: {stmt_no_literals!r}"
        )
    return UsageKind.DISPLAY


def _detect_sign_mode(stmt_no_literals: str) -> SignMode:
    m = _SIGN_SEPARATE_RE.search(stmt_no_literals)
    if not m:
        return SignMode.DEFAULT
    if m.group(1).upper() == "LEADING":
        return SignMode.LEADING_SEPARATE
    return SignMode.TRAILING_SEPARATE


def parse_copybook(text: str, source_format: str = "fixed") -> dict[str, RecordSpec]:
    """Parse 01-level records and elementary fields from a COBOL copybook.

    Supports DISPLAY, COMP-3/PACKED-DECIMAL, COMP/BINARY, FILLER, REDEFINES,
    elementary OCCURS, SIGN LEADING/TRAILING SEPARATE, and skips level-88 items.
    """
    if source_format not in {"fixed", "free"}:
        raise ValueError(f"Unsupported source_format: {source_format!r}")

    normalized = _strip_comments_and_margins(text, source_format)
    statements = _split_cobol_statements(normalized)

    records: dict[str, RecordSpec] = {}
    current_name: str | None = None
    current_fields: list[FieldSpec] = []
    filler_counter = 0
    # Stack of active group REDEFINES: list of (group_level, redefines_target)
    redefine_groups: list[tuple[int, str]] = []

    def _flush_current() -> None:
        if current_name is not None:
            records[current_name] = RecordSpec(name=current_name, fields=list(current_fields))

    for stmt in statements:
        stmt_no_literals = _QUOTED_LITERAL_RE.sub("''", stmt)

        unsupported = _UNSUPPORTED_CLAUSE_RE.search(stmt_no_literals)
        if unsupported:
            raise UnsupportedCobolFeatureError(
                f"Unsupported COBOL clause {unsupported.group(1)!r} in statement: {stmt!r}"
            )

        anon_match = _DECL_ANON_RE.match(stmt)
        if anon_match:
            level = int(anon_match.group(1))
            filler_counter += 1
            name = f"FILLER-{filler_counter:03d}"
            rest = anon_match.group(2).strip()
            is_filler = True
        else:
            decl_match = _DECL_NAMED_RE.match(stmt)
            if not decl_match:
                continue
            level = int(decl_match.group(1))
            raw_name = decl_match.group(2).upper()
            rest = (decl_match.group(3) or "").strip()
            if raw_name == "FILLER":
                filler_counter += 1
                name = f"FILLER-{filler_counter:03d}"
                is_filler = True
            else:
                name = raw_name
                is_filler = False

        if level in {66, 77, 88}:
            continue

        # Pop any group REDEFINES at or deeper than current level
        while redefine_groups and redefine_groups[-1][0] >= level:
            redefine_groups.pop()

        rest_no_literals = _QUOTED_LITERAL_RE.sub("''", rest)
        redef_match = _REDEFINES_RE.search(rest_no_literals)
        explicit_redefines = redef_match.group(1).upper() if redef_match else None
        effective_redefines = explicit_redefines or (
            redefine_groups[-1][1] if redefine_groups else None
        )

        if re.search(r"\bDEPENDING\b", rest_no_literals, re.IGNORECASE):
            raise UnsupportedCobolFeatureError(f"OCCURS DEPENDING ON is not supported: {stmt!r}")
        occurs_match = _OCCURS_RE.search(rest_no_literals)
        occurs = int(occurs_match.group(1)) if occurs_match else 1
        if occurs <= 0:
            raise ValueError(f"OCCURS count must be positive: {stmt!r}")

        if level == 1:
            _flush_current()
            current_name = name
            current_fields = []
            redefine_groups.clear()
            pic_match = _PIC_EXTRACT_RE.search(rest_no_literals)
            if pic_match:
                pic_info = parse_pic(pic_match.group(1))
                current_fields.append(
                    FieldSpec(
                        name=name,
                        pic=pic_info.pic,
                        kind=pic_info.kind,
                        int_digits=pic_info.int_digits,
                        frac_digits=pic_info.frac_digits,
                        length=pic_info.length,
                        signed=pic_info.signed,
                        level=level,
                        usage=_detect_usage(rest_no_literals),
                        sign_mode=_detect_sign_mode(rest_no_literals),
                        is_filler=is_filler,
                        redefines=effective_redefines,
                        occurs=occurs,
                    )
                )
            continue

        if current_name is None:
            raise ValueError(f"Field {name!r} at level {level:02d} declared before any 01 record")

        pic_match = _PIC_EXTRACT_RE.search(rest_no_literals)
        if not pic_match:
            # Intermediate group header: track group REDEFINES if present.
            if explicit_redefines is not None:
                redefine_groups.append((level, explicit_redefines))
            if occurs > 1:
                raise UnsupportedCobolFeatureError(
                    f"Group-level OCCURS is not supported: {stmt!r}"
                )
            continue

        pic_info = parse_pic(pic_match.group(1))
        current_fields.append(
            FieldSpec(
                name=name,
                pic=pic_info.pic,
                kind=pic_info.kind,
                int_digits=pic_info.int_digits,
                frac_digits=pic_info.frac_digits,
                length=pic_info.length,
                signed=pic_info.signed,
                level=level,
                usage=_detect_usage(rest_no_literals),
                sign_mode=_detect_sign_mode(rest_no_literals),
                is_filler=is_filler,
                redefines=effective_redefines,
                occurs=occurs,
            )
        )

    _flush_current()
    return records
