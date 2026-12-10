"""Fixed-width wire and native binary/sequential COBOL record codecs."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from cobol_parity.contract import FieldSpec, PicKind, RecordSpec, SignMode, UsageKind

WIRE_SENTINEL = "|"

_EBCDIC_POS_DIGITS = {0: "{", 1: "A", 2: "B", 3: "C", 4: "D", 5: "E", 6: "F", 7: "G", 8: "H", 9: "I"}
_EBCDIC_NEG_DIGITS = {0: "}", 1: "J", 2: "K", 3: "L", 4: "M", 5: "N", 6: "O", 7: "P", 8: "Q", 9: "R"}
_EBCDIC_POS_REV = {v: str(k) for k, v in _EBCDIC_POS_DIGITS.items()}
_EBCDIC_NEG_REV = {v: str(k) for k, v in _EBCDIC_NEG_DIGITS.items()}


def _to_decimal(value: Any, field: FieldSpec) -> Decimal:
    if isinstance(value, bool):
        raise ValueError(f"Field {field.name} expects a numeric value, got bool")
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Field {field.name} invalid numeric value {value!r}") from exc
    if not dec.is_finite():
        raise ValueError(f"Field {field.name} must be finite, got {value!r}")
    return dec


def _prepare_numeric_digits(field: FieldSpec, value: Any) -> tuple[bool, str]:
    """Validate and convert a numeric value into (is_negative, zero-padded digits)."""
    if value is None:
        raise ValueError(f"Numeric field {field.name} cannot be None")

    dec = _to_decimal(value, field)
    if not field.signed and dec < 0:
        raise ValueError(
            f"Unsigned field {field.name} ({field.pic}) cannot encode negative value {dec}"
        )

    scale = Decimal(10) ** (-field.frac_digits)
    quantized = dec.quantize(scale)
    if quantized != dec:
        raise ValueError(
            f"Field {field.name} ({field.pic}) cannot represent {dec} without precision loss"
        )

    is_negative = quantized < 0
    magnitude = abs(quantized)
    scaled_int = int((magnitude * (Decimal(10) ** field.frac_digits)).to_integral_exact())
    total_digits = field.int_digits + field.frac_digits
    digits_str = str(scaled_int)
    if len(digits_str) > total_digits:
        raise ValueError(
            f"Field {field.name} ({field.pic}) overflows with value {dec}"
        )

    return is_negative, digits_str.zfill(total_digits)


def _digits_to_decimal(field: FieldSpec, digits: str, sign: str) -> Decimal:
    if not digits.isdigit():
        raise ValueError(f"Numeric field {field.name} contains non-digits: {digits!r}")
    if field.frac_digits > 0:
        int_part = digits[: field.int_digits] or "0"
        frac_part = digits[field.int_digits :]
        return Decimal(f"{sign}{int_part}.{frac_part}")
    return Decimal(f"{sign}{digits}")


def encode_field(field: FieldSpec, value: Any) -> str:
    """Encode a single field value into its Stage 1 '|' wire representation."""
    if field.kind == PicKind.ALPHANUMERIC:
        text = "" if value is None else str(value)
        if len(text) > field.length:
            raise ValueError(
                f"Field {field.name} value {text!r} exceeds length {field.length}"
            )
        return text.ljust(field.length, " ")

    is_neg, digits = _prepare_numeric_digits(field, value)
    sign_char = ("-" if is_neg else "+") if field.signed else ""
    return f"{sign_char}{digits}"


def encode_record(spec: RecordSpec, values: dict[str, Any]) -> str:
    """Encode a dictionary of input values into one wire line ending with '|'."""
    parts: list[str] = []
    for field in spec.flat_fields:
        if field.is_filler and field.name not in values:
            val: Any = "" if field.kind == PicKind.ALPHANUMERIC else 0
        elif field.name not in values:
            raise KeyError(f"Missing required field {field.name!r} for record {spec.name}")
        else:
            val = values[field.name]
        parts.append(encode_field(field, val))
    return "".join(parts) + WIRE_SENTINEL


def decode_field(field: FieldSpec, raw: str) -> Decimal | str:
    """Decode a fixed-width wire slice into Decimal or str."""
    if len(raw) != field.wire_length:
        raise ValueError(
            f"Field {field.name} expected {field.wire_length} chars, got {len(raw)}"
        )

    if field.kind == PicKind.ALPHANUMERIC:
        return raw

    if field.signed:
        sign = raw[0]
        if sign not in {"+", "-"}:
            raise ValueError(
                f"Signed field {field.name} expected leading '+' or '-', got {raw!r}"
            )
        digits = raw[1:]
    else:
        sign = ""
        digits = raw

    return _digits_to_decimal(field, digits, sign)


def decode_record(spec: RecordSpec, line: str) -> dict[str, Decimal | str]:
    """Decode one wire line (terminated with '|') into typed field values."""
    clean_line = line.rstrip("\r\n")
    expected_len = spec.wire_length + len(WIRE_SENTINEL)
    if not clean_line.endswith(WIRE_SENTINEL):
        raise ValueError(
            f"Wire line for {spec.name} missing trailing {WIRE_SENTINEL!r} sentinel: {clean_line!r}"
        )
    if len(clean_line) != expected_len:
        raise ValueError(
            f"Wire line for {spec.name} expected length {expected_len}, got {len(clean_line)}"
        )

    payload = clean_line[:-1]
    result: dict[str, Decimal | str] = {}
    offset = 0
    for field in spec.flat_fields:
        end = offset + field.wire_length
        val = decode_field(field, payload[offset:end])
        if not field.is_filler:
            result[field.name] = val
        offset = end
    return result


# ---------------------------------------------------------------------------
# Native COBOL record encoding (DISPLAY / overpunch / COMP-3 / BINARY)
# ---------------------------------------------------------------------------


def native_record_length(spec: RecordSpec) -> int:
    """Total native byte length of a 01-level record."""
    return spec.native_byte_length


def _encode_comp3(digits: str, signed: bool, is_neg: bool, byte_len: int) -> bytes:
    sign_nibble = 0xF if not signed else (0xD if is_neg else 0xC)
    nibbles = [int(ch) for ch in digits]
    # Total nibbles must be even (2 * byte_len). Pad leading 0 if needed.
    if len(nibbles) + 1 < byte_len * 2:
        nibbles = [0] * (byte_len * 2 - 1 - len(nibbles)) + nibbles
    nibbles.append(sign_nibble)
    out = bytearray()
    for i in range(0, len(nibbles), 2):
        out.append((nibbles[i] << 4) | nibbles[i + 1])
    return bytes(out)


def _decode_comp3(field: FieldSpec, raw: bytes) -> Decimal:
    nibbles: list[int] = []
    for byte in raw:
        nibbles.append((byte >> 4) & 0x0F)
        nibbles.append(byte & 0x0F)

    sign_nibble = nibbles[-1]
    digit_nibbles = nibbles[:-1]
    if any(n > 9 for n in digit_nibbles):
        raise ValueError(f"Invalid COMP-3 BCD digit in field {field.name}: {raw.hex()}")
    if sign_nibble not in {0xC, 0xD, 0xF, 0xA, 0xB, 0xE}:
        raise ValueError(f"Invalid COMP-3 sign nibble in field {field.name}: {raw.hex()}")

    total_digits = field.int_digits + field.frac_digits
    digits = "".join(str(n) for n in digit_nibbles)[-total_digits:].zfill(total_digits)
    is_neg = field.signed and sign_nibble in {0xD, 0xB}
    return _digits_to_decimal(field, digits, "-" if is_neg else "")


def _encode_binary(digits: str, signed: bool, is_neg: bool, byte_len: int) -> bytes:
    val = int(digits)
    if is_neg:
        val = -val
    return val.to_bytes(byte_len, byteorder="big", signed=signed)


def _decode_binary(field: FieldSpec, raw: bytes) -> Decimal:
    val = int.from_bytes(raw, byteorder="big", signed=field.signed)
    is_neg = val < 0
    total_digits = field.int_digits + field.frac_digits
    digits = str(abs(val)).zfill(total_digits)
    if len(digits) > total_digits:
        # Preserve magnitude if binary holds slightly larger value than 9s
        int_digits_actual = len(digits) - field.frac_digits
        if field.frac_digits > 0:
            return Decimal(f"{'-' if is_neg else ''}{digits[:int_digits_actual]}.{digits[int_digits_actual:]}")
        return Decimal(f"{'-' if is_neg else ''}{digits}")
    return _digits_to_decimal(field, digits, "-" if is_neg else "")


def encode_native_field(
    field: FieldSpec,
    value: Any,
    sign_encoding: str = "ascii",
) -> bytes:
    """Encode a field into its native COBOL storage representation."""
    if field.kind == PicKind.ALPHANUMERIC:
        text = "" if value is None else str(value)
        if len(text) > field.length:
            raise ValueError(
                f"Field {field.name} value {text!r} exceeds length {field.length}"
            )
        return text.ljust(field.length, " ").encode("ascii")

    is_neg, digits = _prepare_numeric_digits(field, value)

    if field.usage == UsageKind.COMP_3:
        return _encode_comp3(digits, field.signed, is_neg, field.native_byte_length)

    if field.usage == UsageKind.BINARY:
        return _encode_binary(digits, field.signed, is_neg, field.native_byte_length)

    # USAGE DISPLAY
    if not field.signed:
        return digits.encode("ascii")

    if field.sign_mode == SignMode.LEADING_SEPARATE:
        return f"{'-' if is_neg else '+'}{digits}".encode("ascii")

    if field.sign_mode == SignMode.TRAILING_SEPARATE:
        return f"{digits}{'-' if is_neg else '+'}".encode("ascii")

    last_digit = int(digits[-1])
    prefix = digits[:-1]
    if sign_encoding == "ebcdic":
        overpunch = (
            _EBCDIC_NEG_DIGITS[last_digit] if is_neg else _EBCDIC_POS_DIGITS[last_digit]
        )
    else:
        # GnuCOBOL COB_DISPLAY_SIGN=ASCII: positive '0'..'9', negative 'p'..'y'
        overpunch = chr(ord("p") + last_digit) if is_neg else str(last_digit)
    return f"{prefix}{overpunch}".encode("ascii")


def decode_native_field(
    field: FieldSpec,
    raw: bytes,
    sign_encoding: str = "ascii",
) -> Decimal | str:
    """Decode a native COBOL storage byte slice into Decimal or str."""
    if len(raw) != field.native_byte_length:
        raise ValueError(
            f"Native field {field.name} expected {field.native_byte_length} bytes, got {len(raw)}"
        )

    if field.kind == PicKind.ALPHANUMERIC:
        return raw.decode("ascii", errors="replace")

    if field.usage == UsageKind.COMP_3:
        return _decode_comp3(field, raw)

    if field.usage == UsageKind.BINARY:
        return _decode_binary(field, raw)

    # USAGE DISPLAY
    text = raw.decode("ascii")
    if not field.signed:
        return _digits_to_decimal(field, text, "")

    if field.sign_mode == SignMode.LEADING_SEPARATE:
        sign = text[0]
        if sign not in {"+", "-"}:
            raise ValueError(f"Expected leading sign in {field.name}: {text!r}")
        return _digits_to_decimal(field, text[1:], "-" if sign == "-" else "")

    if field.sign_mode == SignMode.TRAILING_SEPARATE:
        sign = text[-1]
        if sign not in {"+", "-"}:
            raise ValueError(f"Expected trailing sign in {field.name}: {text!r}")
        return _digits_to_decimal(field, text[:-1], "-" if sign == "-" else "")

    prefix = text[:-1]
    last = text[-1]
    if sign_encoding == "ebcdic":
        if last in _EBCDIC_POS_REV:
            return _digits_to_decimal(field, prefix + _EBCDIC_POS_REV[last], "")
        if last in _EBCDIC_NEG_REV:
            return _digits_to_decimal(field, prefix + _EBCDIC_NEG_REV[last], "-")
        raise ValueError(f"Invalid EBCDIC overpunch byte {last!r} in {field.name}")

    # ASCII overpunch ('0'..'9' positive, 'p'..'y' negative; also accept '{'/'A'..'I'/'}'/'J'..'R' if present)
    if "0" <= last <= "9":
        return _digits_to_decimal(field, prefix + last, "")
    if "p" <= last <= "y":
        digit = str(ord(last) - ord("p"))
        return _digits_to_decimal(field, prefix + digit, "-")
    if last in _EBCDIC_POS_REV:
        return _digits_to_decimal(field, prefix + _EBCDIC_POS_REV[last], "")
    if last in _EBCDIC_NEG_REV:
        return _digits_to_decimal(field, prefix + _EBCDIC_NEG_REV[last], "-")
    raise ValueError(f"Invalid ASCII overpunch byte {last!r} in {field.name}")


def encode_native_record(
    spec: RecordSpec,
    values: dict[str, Any],
    sign_encoding: str = "ascii",
) -> bytes:
    """Encode a record dictionary into native COBOL bytes."""
    chunks: list[bytes] = []
    for field in spec.flat_fields:
        if field.is_filler and field.name not in values:
            val: Any = "" if field.kind == PicKind.ALPHANUMERIC else 0
        elif field.name not in values:
            raise KeyError(f"Missing required field {field.name!r} for record {spec.name}")
        else:
            val = values[field.name]
        chunks.append(encode_native_field(field, val, sign_encoding=sign_encoding))
    return b"".join(chunks)


def decode_native_record(
    spec: RecordSpec,
    raw: bytes,
    sign_encoding: str = "ascii",
) -> dict[str, Decimal | str]:
    """Decode native COBOL bytes into typed field values (excluding FILLERs)."""
    expected_len = spec.native_byte_length
    if len(raw) != expected_len:
        raise ValueError(
            f"Native record {spec.name} expected {expected_len} bytes, got {len(raw)}"
        )
    result: dict[str, Decimal | str] = {}
    offset = 0
    for field in spec.flat_fields:
        end = offset + field.native_byte_length
        val = decode_native_field(field, raw[offset:end], sign_encoding=sign_encoding)
        if not field.is_filler:
            result[field.name] = val
        offset = end
    return result
