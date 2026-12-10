"""Tests for fixed-width wire encoding and decoding."""

from decimal import Decimal

import pytest

from cobol_parity.codec import decode_record, encode_record
from cobol_parity.contract import FieldSpec, PicKind, RecordSpec


@pytest.fixture()
def sample_record() -> RecordSpec:
    return RecordSpec(
        name="SAMPLE-REC",
        fields=[
            FieldSpec("F-UINT", "9(4)", PicKind.UNSIGNED_INT, int_digits=4),
            FieldSpec("F-SINT", "S9(3)", PicKind.SIGNED_INT, int_digits=3, signed=True),
            FieldSpec(
                "F-UDEC",
                "9(3)V99",
                PicKind.UNSIGNED_DECIMAL,
                int_digits=3,
                frac_digits=2,
            ),
            FieldSpec(
                "F-SDEC",
                "S9(5)V99",
                PicKind.SIGNED_DECIMAL,
                int_digits=5,
                frac_digits=2,
                signed=True,
            ),
            FieldSpec("F-STR", "X(5)", PicKind.ALPHANUMERIC, length=5),
        ],
    )


def test_round_trip_encoding_and_decoding(sample_record: RecordSpec) -> None:
    row = {
        "F-UINT": 42,
        "F-SINT": -7,
        "F-UDEC": Decimal("12.30"),
        "F-SDEC": Decimal("-0.05"),
        "F-STR": "AB ",
    }
    wire = encode_record(sample_record, row)
    assert wire == "0042-00701230-0000005AB   |"

    decoded = decode_record(sample_record, wire)
    assert decoded["F-UINT"] == Decimal("42")
    assert decoded["F-SINT"] == Decimal("-7")
    assert decoded["F-UDEC"] == Decimal("12.30")
    assert decoded["F-SDEC"] == Decimal("-0.05")
    # Trailing spaces in PIC X are preserved by the '|' sentinel.
    assert decoded["F-STR"] == "AB   "


def test_encode_validation_errors(sample_record: RecordSpec) -> None:
    base = {
        "F-UINT": 1,
        "F-SINT": 0,
        "F-UDEC": "1.00",
        "F-SDEC": "0.00",
        "F-STR": "OK",
    }

    with pytest.raises(ValueError, match="negative"):
        encode_record(sample_record, {**base, "F-UINT": -1})

    with pytest.raises(ValueError, match="overflows"):
        encode_record(sample_record, {**base, "F-UINT": 10000})

    with pytest.raises(ValueError, match="exceeds length"):
        encode_record(sample_record, {**base, "F-STR": "TOOLONG"})

    with pytest.raises(ValueError, match="precision loss"):
        encode_record(sample_record, {**base, "F-UDEC": "1.234"})


def test_decode_requires_trailing_sentinel(sample_record: RecordSpec) -> None:
    wire = encode_record(
        sample_record,
        {
            "F-UINT": 1,
            "F-SINT": 2,
            "F-UDEC": "3.45",
            "F-SDEC": "6.78",
            "F-STR": "HI",
        },
    )
    with pytest.raises(ValueError, match="sentinel"):
        decode_record(sample_record, wire[:-1])
