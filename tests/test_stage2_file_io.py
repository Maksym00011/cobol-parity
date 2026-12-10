"""Stage 2 tests: native binary/overpunch codecs, CardDemo copybooks, and FILE_IO runners."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from cobol_parity.codec import decode_native_record, encode_native_record
from cobol_parity.contract import FieldSpec, PicKind, RecordSpec, SignMode, UsageKind, load_contract
from cobol_parity.copybook import parse_copybook
from cobol_parity.engine import DifferentialEngine
from cobol_parity.runners.gnucobol import GnuCobolRunner
from cobol_parity.runners.java import JavaRunner

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CARDDEMO_DIR = PROJECT_ROOT / "examples" / "carddemo"


def test_native_codec_comp3_binary_and_overpunch_round_trip() -> None:
    spec = RecordSpec(
        name="NATIVE-REC",
        fields=[
            FieldSpec("PACKED", "S9(7)V99", PicKind.SIGNED_DECIMAL, 7, 2, signed=True, usage=UsageKind.COMP_3),
            FieldSpec("BIN", "S9(4)", PicKind.SIGNED_INT, 4, 0, signed=True, usage=UsageKind.BINARY),
            FieldSpec("DISP-POS", "S9(4)V99", PicKind.SIGNED_DECIMAL, 4, 2, signed=True),
            FieldSpec("DISP-NEG", "S9(4)V99", PicKind.SIGNED_DECIMAL, 4, 2, signed=True),
            FieldSpec("DISP-SEP", "S9(3)", PicKind.SIGNED_INT, 3, 0, signed=True, sign_mode=SignMode.TRAILING_SEPARATE),
            FieldSpec("FILLER-001", "X(3)", PicKind.ALPHANUMERIC, length=3, is_filler=True),
        ],
    )
    row = {
        "PACKED": Decimal("-12345.67"),
        "BIN": Decimal("-321"),
        "DISP-POS": Decimal("12.34"),
        "DISP-NEG": Decimal("-98.76"),
        "DISP-SEP": Decimal("-45"),
    }
    raw = encode_native_record(spec, row, sign_encoding="ascii")
    assert len(raw) == spec.native_byte_length == 5 + 2 + 6 + 6 + 4 + 3

    decoded = decode_native_record(spec, raw, sign_encoding="ascii")
    assert decoded["PACKED"] == Decimal("-12345.67")
    assert decoded["BIN"] == Decimal("-321")
    assert decoded["DISP-POS"] == Decimal("12.34")
    assert decoded["DISP-NEG"] == Decimal("-98.76")
    assert decoded["DISP-SEP"] == Decimal("-45")
    assert "FILLER-001" not in decoded

    raw_ebc = encode_native_record(spec, row, sign_encoding="ebcdic")
    dec_ebc = decode_native_record(spec, raw_ebc, sign_encoding="ebcdic")
    assert dec_ebc["DISP-NEG"] == Decimal("-98.76")


def test_parse_authentic_carddemo_copybooks() -> None:
    acct = parse_copybook((CARDDEMO_DIR / "cpy" / "CVACT01Y.cpy").read_text(encoding="utf-8"))["ACCOUNT-RECORD"]
    assert acct.native_byte_length == 300
    assert acct.fields[-1].is_filler is True
    assert acct.fields[-1].length == 178

    disc = parse_copybook((CARDDEMO_DIR / "cpy" / "CVTRA02Y.cpy").read_text(encoding="utf-8"))["DIS-GROUP-RECORD"]
    assert disc.native_byte_length == 50

    tran = parse_copybook((CARDDEMO_DIR / "cpy" / "CVTRA05Y.cpy").read_text(encoding="utf-8"))["TRAN-RECORD"]
    assert tran.native_byte_length == 350


def test_carddemo_acct_extract_file_io_good_and_buggy() -> None:
    acct_dir = CARDDEMO_DIR / "acct_extract"
    contract = load_contract(acct_dir / "contract.yaml")

    base_row = {
        "ACCT-ID": 10000000001,
        "ACCT-ACTIVE-STATUS": "Y",
        "ACCT-CURR-BAL": Decimal("333.33"),
        "ACCT-CREDIT-LIMIT": Decimal("1000.00"),
        "ACCT-CASH-CREDIT-LIMIT": Decimal("200.00"),
        "ACCT-OPEN-DATE": "2020-01-01",
        "ACCT-EXPIRAION-DATE": "2028-01-01",
        "ACCT-REISSUE-DATE": "2024-01-01",
        "ACCT-CURR-CYC-CREDIT": Decimal("0.00"),
        "ACCT-CURR-CYC-DEBIT": Decimal("333.33"),
        "ACCT-ADDR-ZIP": "10001",
        "ACCT-GROUP-ID": "GRP001",
    }
    rows = [
        base_row,
        # Exact at limit -> COBOL over-limit='N', Buggy Java '>=' says 'Y'
        {**base_row, "ACCT-ID": 10000000002, "ACCT-CURR-BAL": Decimal("1000.00")},
        # Fractional util 333.33 / 600.00 * 100 = 55.555 -> COBOL 55.55, Buggy 55.56
        {**base_row, "ACCT-ID": 10000000003, "ACCT-CREDIT-LIMIT": Decimal("600.00")},
        # Negative balance (credit refund)
        {**base_row, "ACCT-ID": 10000000004, "ACCT-CURR-BAL": Decimal("-50.25")},
    ]

    legacy = GnuCobolRunner(source_path=acct_dir / "CARDACCT.cbl")
    good = JavaRunner(source_path=acct_dir / "CardAcctGood.java")
    buggy = JavaRunner(source_path=acct_dir / "CardAcctBuggy.java")
    try:
        good_report = DifferentialEngine(legacy, good).verify(contract, rows)
        assert good_report.passed is True
        assert good_report.matched_cases == 4

        buggy_report = DifferentialEngine(legacy, buggy).verify(contract, rows)
        assert buggy_report.passed is False
        assert buggy_report.mismatched_cases == 2
    finally:
        legacy.close()
        good.close()
        buggy.close()
