"""Formal module contract definitions and YAML loader."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

if TYPE_CHECKING:
    from cobol_parity.waivers import WaiverRule


class ExecutionMode(str, Enum):
    """Execution model of the COBOL program under test."""

    SUBPROGRAM = "subprogram"
    FILE_IO = "file_io"


class PicKind(str, Enum):
    """Supported COBOL PIC classifications."""

    UNSIGNED_INT = "unsigned_int"
    SIGNED_INT = "signed_int"
    UNSIGNED_DECIMAL = "unsigned_decimal"
    SIGNED_DECIMAL = "signed_decimal"
    ALPHANUMERIC = "alphanumeric"


class UsageKind(str, Enum):
    """COBOL storage usage modes."""

    DISPLAY = "display"
    COMP_3 = "comp-3"
    BINARY = "binary"


class SignMode(str, Enum):
    """Sign representation for USAGE DISPLAY signed numerics."""

    DEFAULT = "default"
    LEADING_SEPARATE = "leading_separate"
    TRAILING_SEPARATE = "trailing_separate"


@dataclass(frozen=True)
class FieldSpec:
    """Specification of a single elementary COBOL data item."""

    name: str
    pic: str
    kind: PicKind
    int_digits: int = 0
    frac_digits: int = 0
    length: int = 0
    signed: bool = False
    level: int = 5
    usage: UsageKind = UsageKind.DISPLAY
    sign_mode: SignMode = SignMode.DEFAULT
    is_filler: bool = False
    redefines: str | None = None
    occurs: int = 1

    @property
    def is_numeric(self) -> bool:
        return self.kind != PicKind.ALPHANUMERIC

    @property
    def wire_length(self) -> int:
        if self.kind == PicKind.ALPHANUMERIC:
            return self.length
        return (1 if self.signed else 0) + int(self.int_digits) + int(self.frac_digits)

    @property
    def native_byte_length(self) -> int:
        if self.kind == PicKind.ALPHANUMERIC:
            return self.length
        total_digits = self.int_digits + self.frac_digits
        if self.usage == UsageKind.COMP_3:
            return (total_digits + 2) // 2
        if self.usage == UsageKind.BINARY:
            if total_digits <= 4:
                return 2
            if total_digits <= 9:
                return 4
            return 8
        # USAGE DISPLAY
        sep = 1 if (self.signed and self.sign_mode != SignMode.DEFAULT) else 0
        return sep + total_digits

    @property
    def min_value(self) -> Decimal | None:
        if not self.is_numeric:
            return None
        if not self.signed:
            if self.frac_digits > 0:
                return Decimal(f"0.{'0' * self.frac_digits}")
            return Decimal("0")
        return -self._max_magnitude()

    @property
    def max_value(self) -> Decimal | None:
        if not self.is_numeric:
            return None
        return self._max_magnitude()

    def _max_magnitude(self) -> Decimal:
        int_part = "9" * self.int_digits if self.int_digits > 0 else "0"
        if self.frac_digits > 0:
            return Decimal(f"{int_part}.{'9' * self.frac_digits}")
        return Decimal(int_part)


@dataclass(frozen=True)
class RecordSpec:
    """Specification of a 01-level COBOL record."""

    name: str
    fields: list[FieldSpec]

    @property
    def active_fields(self) -> list[FieldSpec]:
        """Fields that occupy primary record storage (excluding REDEFINES overlays)."""
        return [f for f in self.fields if f.redefines is None]

    @property
    def flat_fields(self) -> list[FieldSpec]:
        """Active fields expanded for OCCURS > 1."""
        expanded: list[FieldSpec] = []
        for f in self.active_fields:
            if f.occurs <= 1:
                expanded.append(f)
            else:
                for idx in range(1, f.occurs + 1):
                    expanded.append(
                        FieldSpec(
                            name=f"{f.name}__{idx}",
                            pic=f.pic,
                            kind=f.kind,
                            int_digits=f.int_digits,
                            frac_digits=f.frac_digits,
                            length=f.length,
                            signed=f.signed,
                            level=f.level,
                            usage=f.usage,
                            sign_mode=f.sign_mode,
                            is_filler=f.is_filler,
                            redefines=None,
                            occurs=1,
                        )
                    )
        return expanded

    @property
    def data_fields(self) -> list[FieldSpec]:
        """Non-filler expanded fields."""
        return [f for f in self.flat_fields if not f.is_filler]

    @property
    def wire_length(self) -> int:
        return sum(f.wire_length for f in self.flat_fields)

    @property
    def native_byte_length(self) -> int:
        return sum(f.native_byte_length for f in self.flat_fields)


@dataclass(frozen=True)
class FileBinding:
    """DD file binding for FILE_IO mode."""

    dd_name: str
    direction: str
    organization: str
    record: RecordSpec


@dataclass(frozen=True)
class CompareRule:
    """Field comparison rules for differential verification."""

    trim_strings: bool = False
    decimal_tolerance: Decimal = Decimal("0")
    ignore_fields: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ModuleContract:
    """Complete contract describing inputs, outputs, files, and comparison rules."""

    name: str
    program_id: str
    input_record: RecordSpec
    output_record: RecordSpec
    mode: ExecutionMode = ExecutionMode.SUBPROGRAM
    source_format: str = "fixed"
    copybook_path: Path | None = None
    compare_rules: CompareRule = field(default_factory=CompareRule)
    input_files: list[FileBinding] = field(default_factory=list)
    output_files: list[FileBinding] = field(default_factory=list)
    sign_encoding: str = "ascii"
    copybook_paths: list[Path] = field(default_factory=list)
    waivers: list[WaiverRule] = field(default_factory=list)


def _record_from_inline(name: str, items: list[dict[str, Any]]) -> RecordSpec:
    from cobol_parity.copybook import parse_pic

    fields: list[FieldSpec] = []
    for item in items:
        pic_info = parse_pic(str(item["pic"]))
        usage = UsageKind(str(item.get("usage", UsageKind.DISPLAY.value)).lower())
        sign_mode = SignMode(str(item.get("sign_mode", SignMode.DEFAULT.value)).lower())
        fields.append(
            FieldSpec(
                name=str(item["name"]).upper(),
                pic=pic_info.pic,
                kind=pic_info.kind,
                int_digits=pic_info.int_digits,
                frac_digits=pic_info.frac_digits,
                length=pic_info.length,
                signed=pic_info.signed,
                level=int(item.get("level", 5)),
                usage=usage,
                sign_mode=sign_mode,
                is_filler=bool(item.get("is_filler", False)),
                redefines=item.get("redefines"),
                occurs=int(item.get("occurs", 1)),
            )
        )
    return RecordSpec(name=name.upper(), fields=fields)


def _resolve_record(
    ref: Any,
    records: dict[str, RecordSpec],
    copybook_desc: str,
) -> RecordSpec:
    if isinstance(ref, str):
        key = ref.upper()
        if key not in records:
            raise ValueError(f"Record {key!r} not found in copybooks ({copybook_desc})")
        return records[key]
    if isinstance(ref, dict):
        return _record_from_inline(ref["name"], ref["fields"])
    raise ValueError("Record reference must be a record name string or inline mapping")


def load_contract(path: Path) -> ModuleContract:
    """Load a ModuleContract from a YAML contract file."""
    from cobol_parity.copybook import parse_copybook
    from cobol_parity.waivers import parse_waiver_list

    contract_path = Path(path).resolve()
    raw = yaml.safe_load(contract_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Contract file must contain a YAML mapping: {contract_path}")

    mode = ExecutionMode(raw.get("mode", ExecutionMode.SUBPROGRAM.value))
    source_format = str(raw.get("source_format", "fixed")).lower()
    if source_format not in {"fixed", "free"}:
        raise ValueError(f"Unsupported source_format: {source_format!r}")

    copybook_paths: list[Path] = []
    if raw.get("copybook") is not None:
        copybook_paths.append((contract_path.parent / str(raw["copybook"])).resolve())
    for extra_cpy in raw.get("copybooks") or []:
        resolved = (contract_path.parent / str(extra_cpy)).resolve()
        if resolved not in copybook_paths:
            copybook_paths.append(resolved)

    copybook_path = copybook_paths[0] if copybook_paths else None
    records: dict[str, RecordSpec] = {}
    for cpy in copybook_paths:
        parsed = parse_copybook(cpy.read_text(encoding="utf-8"), source_format=source_format)
        records.update(parsed)

    copybook_desc = ", ".join(str(p) for p in copybook_paths) or "inline"

    input_files: list[FileBinding] = []
    output_files: list[FileBinding] = []
    for raw_fb in raw.get("input_files") or []:
        rec = _resolve_record(raw_fb["record"], records, copybook_desc)
        input_files.append(
            FileBinding(
                dd_name=str(raw_fb["dd_name"]).upper(),
                direction="input",
                organization=str(raw_fb.get("organization", "line_sequential")).lower(),
                record=rec,
            )
        )
    for raw_fb in raw.get("output_files") or []:
        rec = _resolve_record(raw_fb["record"], records, copybook_desc)
        output_files.append(
            FileBinding(
                dd_name=str(raw_fb["dd_name"]).upper(),
                direction="output",
                organization=str(raw_fb.get("organization", "line_sequential")).lower(),
                record=rec,
            )
        )

    if "input_record" in raw:
        input_record = _resolve_record(raw["input_record"], records, copybook_desc)
    elif input_files:
        input_record = input_files[0].record
    else:
        raise ValueError("Contract must define input_record or input_files")

    if "output_record" in raw:
        output_record = _resolve_record(raw["output_record"], records, copybook_desc)
    elif output_files:
        output_record = output_files[0].record
    else:
        raise ValueError("Contract must define output_record or output_files")

    raw_rules = raw.get("compare_rules") or {}
    compare_rules = CompareRule(
        trim_strings=bool(raw_rules.get("trim_strings", False)),
        decimal_tolerance=Decimal(str(raw_rules.get("decimal_tolerance", "0"))),
        ignore_fields=[str(f).upper() for f in raw_rules.get("ignore_fields", [])],
    )

    sign_encoding = str(raw.get("sign_encoding", "ascii")).lower()
    if sign_encoding not in {"ascii", "ebcdic"}:
        raise ValueError(f"Unsupported sign_encoding: {sign_encoding!r}")

    waivers = parse_waiver_list(raw.get("waivers") or [])
    if raw.get("waivers_file"):
        from cobol_parity.waivers import load_waivers

        waivers.extend(load_waivers((contract_path.parent / str(raw["waivers_file"])).resolve()))

    return ModuleContract(
        name=str(raw["name"]),
        program_id=str(raw["program_id"]).upper(),
        mode=mode,
        source_format=source_format,
        copybook_path=copybook_path,
        input_record=input_record,
        output_record=output_record,
        compare_rules=compare_rules,
        input_files=input_files,
        output_files=output_files,
        sign_encoding=sign_encoding,
        copybook_paths=copybook_paths,
        waivers=waivers,
    )
