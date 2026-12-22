"""Tests for COBOL copybook and PIC parsing (Stage 1 + Stage 2 extensions)."""

from decimal import Decimal

import pytest

from cobol_parity.contract import PicKind, SignMode, UsageKind
from cobol_parity.copybook import UnsupportedCobolFeatureError, parse_copybook, parse_pic


def test_parse_pic_basic_types() -> None:
    p_uint = parse_pic("9(5)")
    assert p_uint.kind == PicKind.UNSIGNED_INT
    assert p_uint.int_digits == 5
    assert p_uint.frac_digits == 0
    assert p_uint.signed is False

    p_uint_rep = parse_pic("999")
    assert p_uint_rep.kind == PicKind.UNSIGNED_INT
    assert p_uint_rep.int_digits == 3

    p_sint = parse_pic("S9(4)")
    assert p_sint.kind == PicKind.SIGNED_INT
    assert p_sint.int_digits == 4
    assert p_sint.signed is True

    p_udec = parse_pic("9(3)V99")
    assert p_udec.kind == PicKind.UNSIGNED_DECIMAL
    assert p_udec.int_digits == 3
    assert p_udec.frac_digits == 2
    assert p_udec.signed is False

    p_sdec = parse_pic("PIC S9(7)V9(2)")
    assert p_sdec.kind == PicKind.SIGNED_DECIMAL
    assert p_sdec.int_digits == 7
    assert p_sdec.frac_digits == 2
    assert p_sdec.signed is True

    p_alpha = parse_pic("X(10)")
    assert p_alpha.kind == PicKind.ALPHANUMERIC
    assert p_alpha.length == 10

    p_alpha_rep = parse_pic("xx")
    assert p_alpha_rep.kind == PicKind.ALPHANUMERIC
    assert p_alpha_rep.length == 2

    p_alpha_a = parse_pic("A(4)")
    assert p_alpha_a.kind == PicKind.ALPHANUMERIC
    assert p_alpha_a.length == 4


def test_parse_pic_case_insensitive_and_is_keyword() -> None:
    p = parse_pic("picture is s9(3)v99.")
    assert p.kind == PicKind.SIGNED_DECIMAL
    assert p.int_digits == 3
    assert p.frac_digits == 2
    assert p.signed is True


def test_parse_pic_rejects_unsupported_symbols() -> None:
    for bad in ("Z(5)9.99", "$$9.99", "999P"):
        with pytest.raises(UnsupportedCobolFeatureError):
            parse_pic(bad)


def test_parse_copybook_fixed_format_multiple_records_and_ranges() -> None:
    cpy = "\n".join(
        [
            "000100* Comment line should be ignored",
            "000200 01  FEE-REQUEST.",
            "000300     05  REQ-AMOUNT      PIC S9(7)V99.",
            "000400     05  REQ-TIER        PIC X(4).",
            "000500         88 TIER-GOLD    VALUE 'GOLD'.",
            "000600     05  REQ-COUNT       PIC 9(3).",
            "000700 01  FEE-RESPONSE.",
            "000800     05  RES-FEE         PIC 9(5)V99.",
            "000900     05  RES-STATUS      PIC XX.",
        ]
    )
    records = parse_copybook(cpy, source_format="fixed")
    assert set(records.keys()) == {"FEE-REQUEST", "FEE-RESPONSE"}

    req = records["FEE-REQUEST"]
    assert [f.name for f in req.fields] == ["REQ-AMOUNT", "REQ-TIER", "REQ-COUNT"]
    assert req.wire_length == (1 + 7 + 2) + 4 + 3

    amt = req.fields[0]
    assert amt.min_value == Decimal("-9999999.99")
    assert amt.max_value == Decimal("9999999.99")

    cnt = req.fields[2]
    assert cnt.min_value == Decimal("0")
    assert cnt.max_value == Decimal("999")

    res = records["FEE-RESPONSE"]
    assert res.fields[0].min_value == Decimal("0.00")
    assert res.fields[0].max_value == Decimal("99999.99")
    assert res.fields[1].length == 2
    assert res.fields[1].min_value is None


def test_parse_copybook_stage2_comp3_redefines_occurs_filler_sign() -> None:
    cpy = "\n".join(
        [
            "       01  ADV-REC.",
            "           05  AMT-PACKED      PIC S9(7)V99 COMP-3.",
            "           05  BIN-COUNT       PIC 9(4) BINARY.",
            "           05  RAW-DATE        PIC X(8).",
            "           05  DATE-PARTS REDEFINES RAW-DATE.",
            "               10  YR          PIC 9(4).",
            "               10  MO          PIC 9(2).",
            "               10  DY          PIC 9(2).",
            "           05  BUCKET          PIC 9(3) OCCURS 3 TIMES.",
            "           05  SIGN-SEP        PIC S9(3) SIGN LEADING SEPARATE.",
            "           05  FILLER          PIC X(5).",
        ]
    )
    rec = parse_copybook(cpy, source_format="fixed")["ADV-REC"]
    by_name = {f.name: f for f in rec.fields}
    assert by_name["AMT-PACKED"].usage == UsageKind.COMP_3
    assert by_name["AMT-PACKED"].native_byte_length == 5
    assert by_name["BIN-COUNT"].usage == UsageKind.BINARY
    assert by_name["BIN-COUNT"].native_byte_length == 2
    assert by_name["YR"].redefines == "RAW-DATE"
    assert by_name["BUCKET"].occurs == 3
    assert by_name["SIGN-SEP"].sign_mode == SignMode.LEADING_SEPARATE
    assert by_name["SIGN-SEP"].native_byte_length == 4
    # REDEFINES fields excluded from active byte length: 5 + 2 + 8 + (3*3) + 4 + 5 = 33
    assert rec.native_byte_length == 33
    assert [f.name for f in rec.data_fields if f.name.startswith("BUCKET")] == [
        "BUCKET__1",
        "BUCKET__2",
        "BUCKET__3",
    ]


@pytest.mark.parametrize(
    "snippet",
    [
        "       01  REC.\n           05 FLD PIC S9(7) POINTER.\n",
        "       01  REC.\n           05 ITEMS PIC 9(3) OCCURS 5 INDEXED BY IDX.\n",
        "       01  REC.\n           05 FLT COMP-1.\n",
    ],
)
def test_parse_copybook_rejects_unsupported_clauses(snippet: str) -> None:
    with pytest.raises(UnsupportedCobolFeatureError):
        parse_copybook(snippet, source_format="fixed")


def test_occurs_depending_on_is_rejected_instead_of_read_as_one_item() -> None:
    cpy = "       01  R.\n           05  A PIC X OCCURS 1 TO 5 TIMES DEPENDING ON N.\n"
    with pytest.raises(UnsupportedCobolFeatureError, match="DEPENDING"):
        parse_copybook(cpy)
