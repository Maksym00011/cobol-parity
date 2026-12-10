"""GnuCOBOL execution runner for SUBPROGRAM and FILE_IO modes."""

from __future__ import annotations

import atexit
import hashlib
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from cobol_parity.codec import (
    decode_native_record,
    decode_record,
    encode_native_record,
    encode_record,
)
from cobol_parity.contract import (
    ExecutionMode,
    FileBinding,
    ModuleContract,
    RecordSpec,
    UsageKind,
)
from cobol_parity.runner import Runner, RunnerError, run_program


def _emit_fixed(lines: list[str], text: str) -> None:
    """Append fixed-format COBOL lines starting at col 8 and staying <= col 72."""
    max_content = 65
    if len(text) <= max_content:
        lines.append(f"       {text}")
        return

    words = text.split(" ")
    current = ""
    indent = ""
    for word in words:
        candidate = f"{current} {word}".strip() if current else word
        if len(indent + candidate) <= max_content:
            current = candidate
        else:
            if not current:
                raise RunnerError(f"COBOL token exceeds 65-column fixed-format limit: {word!r}")
            lines.append(f"       {indent}{current}")
            indent = "    "
            current = word
    if current:
        lines.append(f"       {indent}{current}")


def _emit_wire_fields(lines: list[str], prefix: str, record: RecordSpec) -> list[str]:
    wire_names: list[str] = []
    for idx, field in enumerate(record.flat_fields, start=1):
        wname = f"{prefix}-{idx:03d}"
        wire_names.append(wname)
        if field.signed:
            clause = f"05 {wname} PIC {field.pic} SIGN LEADING SEPARATE."
        else:
            clause = f"05 {wname} PIC {field.pic}."
        _emit_fixed(lines, clause)
    return wire_names


def _emit_native_record(lines: list[str], record: RecordSpec) -> None:
    _emit_fixed(lines, f"01 {record.name}.")
    for field in record.flat_fields:
        name = "FILLER" if field.is_filler else field.name
        usage_suffix = ""
        if field.usage == UsageKind.COMP_3:
            usage_suffix = " COMP-3"
        elif field.usage == UsageKind.BINARY:
            usage_suffix = " COMP"
        _emit_fixed(lines, f"    05 {name} PIC {field.pic}{usage_suffix}.")


def _build_subprogram_harness(contract: ModuleContract) -> str:
    """Generate a fixed-format COBOL batch harness for CALL-based subprograms."""
    lines: list[str] = []
    _emit_fixed(lines, "IDENTIFICATION DIVISION.")
    _emit_fixed(lines, "PROGRAM-ID. PARITY-HARNESS.")
    _emit_fixed(lines, "ENVIRONMENT DIVISION.")
    _emit_fixed(lines, "INPUT-OUTPUT SECTION.")
    _emit_fixed(lines, "FILE-CONTROL.")
    _emit_fixed(lines, 'SELECT INFILE ASSIGN TO "in.dat"')
    _emit_fixed(lines, "    ORGANIZATION IS LINE SEQUENTIAL.")
    _emit_fixed(lines, 'SELECT OUTFILE ASSIGN TO "out.dat"')
    _emit_fixed(lines, "    ORGANIZATION IS LINE SEQUENTIAL.")
    _emit_fixed(lines, "DATA DIVISION.")
    _emit_fixed(lines, "FILE SECTION.")
    _emit_fixed(lines, "FD INFILE.")
    _emit_fixed(lines, "01 IN-WIRE-REC.")
    in_wire_names = _emit_wire_fields(lines, "W-IN", contract.input_record)
    _emit_fixed(lines, "    05 W-IN-END PIC X.")
    _emit_fixed(lines, "FD OUTFILE.")
    _emit_fixed(lines, "01 OUT-WIRE-REC.")
    out_wire_names = _emit_wire_fields(lines, "W-OUT", contract.output_record)
    _emit_fixed(lines, "    05 W-OUT-END PIC X.")
    _emit_fixed(lines, "WORKING-STORAGE SECTION.")
    _emit_fixed(lines, "01 WS-EOF PIC X VALUE 'N'.")
    _emit_native_record(lines, contract.input_record)
    _emit_native_record(lines, contract.output_record)
    _emit_fixed(lines, "PROCEDURE DIVISION.")
    _emit_fixed(lines, "MAIN-PARA.")
    _emit_fixed(lines, "OPEN INPUT INFILE OUTPUT OUTFILE.")
    _emit_fixed(lines, "PERFORM UNTIL WS-EOF = 'Y'")
    _emit_fixed(lines, "    READ INFILE")
    _emit_fixed(lines, "        AT END")
    _emit_fixed(lines, "            MOVE 'Y' TO WS-EOF")
    _emit_fixed(lines, "        NOT AT END")
    _emit_fixed(lines, f"            INITIALIZE {contract.input_record.name}")
    _emit_fixed(lines, f"            INITIALIZE {contract.output_record.name}")
    for wname, field in zip(in_wire_names, contract.input_record.flat_fields, strict=True):
        if not field.is_filler:
            _emit_fixed(lines, f"            MOVE {wname} TO {field.name}")
    _emit_fixed(
        lines,
        f"            CALL '{contract.program_id}' USING "
        f"{contract.input_record.name} {contract.output_record.name}",
    )
    for wname, field in zip(out_wire_names, contract.output_record.flat_fields, strict=True):
        if not field.is_filler:
            _emit_fixed(lines, f"            MOVE {field.name} TO {wname}")
        else:
            _emit_fixed(lines, f"            MOVE SPACES TO {wname}")
    _emit_fixed(lines, "            MOVE '|' TO W-OUT-END")
    _emit_fixed(lines, "            WRITE OUT-WIRE-REC")
    _emit_fixed(lines, "    END-READ")
    _emit_fixed(lines, "END-PERFORM.")
    _emit_fixed(lines, "CLOSE INFILE OUTFILE.")
    _emit_fixed(lines, "STOP RUN.")
    return "\n".join(lines) + "\n"


def _write_native_file(
    path: Path,
    binding: FileBinding,
    rows: list[dict[str, Any]],
    sign_encoding: str,
) -> None:
    encoded = [
        encode_native_record(binding.record, row, sign_encoding=sign_encoding) for row in rows
    ]
    if binding.organization == "line_sequential":
        payload = b"\n".join(encoded) + (b"\n" if encoded else b"")
    elif binding.organization == "sequential":
        payload = b"".join(encoded)
    else:
        raise RunnerError(f"Unsupported file organization: {binding.organization!r}")
    path.write_bytes(payload)


def _read_native_file(
    path: Path,
    binding: FileBinding,
    sign_encoding: str,
) -> list[dict[str, Any]]:
    if not path.exists():
        raise RunnerError(f"COBOL output file not found for DD {binding.dd_name}: {path}")
    raw = path.read_bytes()
    if not raw:
        return []

    rec_len = binding.record.native_byte_length
    if binding.organization == "line_sequential":
        lines = raw.split(b"\n")
        if lines and lines[-1] == b"":
            lines = lines[:-1]
        out: list[dict[str, Any]] = []
        for line in lines:
            clean = line.rstrip(b"\r")
            if len(clean) < rec_len:
                clean = clean.ljust(rec_len, b" ")
            out.append(decode_native_record(binding.record, clean, sign_encoding=sign_encoding))
        return out

    if binding.organization == "sequential":
        if len(raw) % rec_len != 0:
            raise RunnerError(
                f"Sequential output {binding.dd_name} size {len(raw)} is not a multiple "
                f"of record length {rec_len}"
            )
        return [
            decode_native_record(
                binding.record,
                raw[i : i + rec_len],
                sign_encoding=sign_encoding,
            )
            for i in range(0, len(raw), rec_len)
        ]

    raise RunnerError(f"Unsupported file organization: {binding.organization!r}")


class GnuCobolRunner(Runner):
    """Runs legacy COBOL programs via GnuCOBOL (`cobc`) with compilation caching."""

    def __init__(
        self,
        source_path: Path,
        cobc_path: str = "cobc",
        dialect: str = "ibm",
        copybook_dirs: list[Path] | None = None,
    ) -> None:
        self.source_path = Path(source_path).resolve()
        self.cobc_path = cobc_path
        self.dialect = dialect
        self.copybook_dirs = [Path(p).resolve() for p in (copybook_dirs or [])]
        self._cache_dir: Path | None = None
        self._compiled: dict[str, Path] = {}
        atexit.register(self.close)

    def close(self) -> None:
        if self._cache_dir is not None and self._cache_dir.exists():
            shutil.rmtree(self._cache_dir, ignore_errors=True)
        self._cache_dir = None
        self._compiled.clear()

    def _resolve_cobc(self) -> str:
        resolved = shutil.which(self.cobc_path)
        if resolved is None:
            raise RunnerError(f"GnuCOBOL compiler not found: {self.cobc_path!r}")
        return resolved

    def _ensure_cache_dir(self) -> Path:
        if self._cache_dir is None or not self._cache_dir.exists():
            self._cache_dir = Path(tempfile.mkdtemp(prefix="cobol_parity_cobol_cache_"))
        return self._cache_dir

    def _build_binary(self, contract: ModuleContract) -> Path:
        if not self.source_path.exists():
            raise RunnerError(f"COBOL source file not found: {self.source_path}")

        src_bytes = self.source_path.read_bytes()
        key_material = (
            f"{contract.mode.value}|{contract.program_id}|{contract.source_format}|"
            f"{contract.input_record.name}|{contract.output_record.name}|"
            f"{hashlib.sha256(src_bytes).hexdigest()}"
        )
        cache_key = hashlib.sha256(key_material.encode("utf-8")).hexdigest()[:16]
        cached = self._compiled.get(cache_key)
        if cached is not None and cached.exists():
            return cached

        cobc_bin = self._resolve_cobc()
        cache_dir = self._ensure_cache_dir()
        build_dir = cache_dir / cache_key
        build_dir.mkdir(parents=True, exist_ok=True)
        bin_path = build_dir / "parity_runner"

        cmd: list[str] = [
            cobc_bin,
            "-x",
            f"-std={self.dialect}",
            "-ext",
            "cpy",
        ]
        if contract.source_format == "free":
            cmd.append("-free")

        include_dirs: list[Path] = []
        for cpy in contract.copybook_paths:
            include_dirs.append(cpy.parent)
        if contract.copybook_path is not None:
            include_dirs.append(contract.copybook_path.parent)
        include_dirs.append(self.source_path.parent)
        include_dirs.extend(self.copybook_dirs)

        seen_dirs: set[Path] = set()
        for inc in include_dirs:
            if inc not in seen_dirs:
                seen_dirs.add(inc)
                cmd.extend(["-I", str(inc)])

        if contract.mode == ExecutionMode.SUBPROGRAM:
            harness_path = build_dir / "PARITY-HARNESS.cbl"
            harness_path.write_text(_build_subprogram_harness(contract), encoding="utf-8")
            cmd.extend([str(harness_path), str(self.source_path), "-o", str(bin_path)])
        else:
            cmd.extend([str(self.source_path), "-o", str(bin_path)])

        compile_res = subprocess.run(
            cmd,
            cwd=build_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        if compile_res.returncode != 0:
            raise RunnerError(
                f"GnuCOBOL compilation failed (exit {compile_res.returncode}):\n"
                f"STDOUT:\n{compile_res.stdout}\nSTDERR:\n{compile_res.stderr}"
            )

        self._compiled[cache_key] = bin_path
        return bin_path

    def run_files(
        self,
        contract: ModuleContract,
        input_datasets: dict[str, list[dict[str, Any]]],
    ) -> dict[str, list[dict[str, Any]]]:
        if contract.mode != ExecutionMode.FILE_IO:
            raise RunnerError("run_files is only valid for FILE_IO contracts")
        if not contract.input_files or not contract.output_files:
            raise RunnerError("FILE_IO contract must declare input_files and output_files")

        bin_path = self._build_binary(contract)
        with tempfile.TemporaryDirectory(prefix="cobol_parity_file_run_") as tmp:
            run_dir = Path(tmp)
            env = os.environ.copy()
            env["COB_DISPLAY_SIGN"] = "EBCDIC" if contract.sign_encoding == "ebcdic" else "ASCII"

            for fb in contract.input_files:
                file_path = run_dir / f"{fb.dd_name}.in"
                rows = input_datasets.get(fb.dd_name, [])
                _write_native_file(file_path, fb, rows, contract.sign_encoding)
                env[f"DD_{fb.dd_name}"] = str(file_path)
                env[f"dd_{fb.dd_name}"] = str(file_path)

            out_paths: dict[str, Path] = {}
            for fb in contract.output_files:
                file_path = run_dir / f"{fb.dd_name}.out"
                out_paths[fb.dd_name] = file_path
                env[f"DD_{fb.dd_name}"] = str(file_path)
                env[f"dd_{fb.dd_name}"] = str(file_path)

            run_res = run_program(
                [str(bin_path)],
                cwd=run_dir,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            if run_res.returncode != 0:
                raise RunnerError(
                    f"COBOL FILE_IO runner exited with {run_res.returncode}:\n"
                    f"STDOUT:\n{run_res.stdout}\nSTDERR:\n{run_res.stderr}"
                )

            return {
                fb.dd_name: _read_native_file(
                    out_paths[fb.dd_name],
                    fb,
                    contract.sign_encoding,
                )
                for fb in contract.output_files
            }

    def run_batch(
        self,
        contract: ModuleContract,
        inputs: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        if contract.mode == ExecutionMode.FILE_IO:
            if not contract.input_files or not contract.output_files:
                raise RunnerError("FILE_IO contract must declare input_files and output_files")
            if not inputs:
                return []
            primary_in = contract.input_files[0].dd_name
            primary_out = contract.output_files[0].dd_name
            outputs = self.run_files(contract, {primary_in: inputs})
            return outputs[primary_out]

        if not inputs:
            return []

        bin_path = self._build_binary(contract)

        with tempfile.TemporaryDirectory(prefix="cobol_parity_cobol_") as tmp:
            workdir = Path(tmp)
            in_lines = [encode_record(contract.input_record, row) for row in inputs]
            (workdir / "in.dat").write_text("\n".join(in_lines) + "\n", encoding="utf-8")

            run_res = run_program(
                [str(bin_path)],
                cwd=workdir,
                capture_output=True,
                text=True,
                check=False,
            )
            if run_res.returncode != 0:
                raise RunnerError(
                    f"COBOL runner exited with {run_res.returncode}:\n"
                    f"STDOUT:\n{run_res.stdout}\nSTDERR:\n{run_res.stderr}"
                )

            out_file = workdir / "out.dat"
            if not out_file.exists():
                raise RunnerError("COBOL runner did not produce out.dat")

            raw_lines = out_file.read_text(encoding="utf-8").splitlines()
            if len(raw_lines) != len(inputs):
                raise RunnerError(
                    f"COBOL output line count mismatch: expected {len(inputs)}, got {len(raw_lines)}"
                )

            return [decode_record(contract.output_record, line) for line in raw_lines]
