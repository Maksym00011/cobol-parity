"""Java execution runner for SUBPROGRAM and FILE_IO modes."""

from __future__ import annotations

import atexit
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from cobol_parity.codec import (
    decode_record,
    encode_record,
)
from cobol_parity.contract import ExecutionMode, FieldSpec, ModuleContract, PicKind
from cobol_parity.runner import Runner, RunnerError, run_program
from cobol_parity.runners.gnucobol import _read_native_file, _write_native_file

_PACKAGE_RE = re.compile(r"^\s*package\s+([a-zA-Z0-9_.]+)\s*;", re.MULTILINE)
_MAIN_METHOD_RE = re.compile(r"\bpublic\s+static\s+void\s+main\s*\(")


def _resolve_java_tools(java_home: Path | None = None) -> tuple[Path, Path]:
    """Locate working javac and java binaries, avoiding macOS /usr/bin stubs."""
    candidate_bins: list[Path] = []
    if java_home is not None:
        candidate_bins.append(Path(java_home) / "bin")
    env_home = os.environ.get("JAVA_HOME")
    if env_home:
        candidate_bins.append(Path(env_home) / "bin")

    candidate_bins.extend(
        [
            Path("/opt/homebrew/opt/openjdk@21/bin"),
            Path("/opt/homebrew/opt/openjdk/bin"),
            Path("/usr/local/opt/openjdk@21/bin"),
            Path("/usr/local/opt/openjdk/bin"),
        ]
    )

    which_javac = shutil.which("javac")
    if which_javac:
        candidate_bins.append(Path(which_javac).parent)

    seen: set[Path] = set()
    for bin_dir in candidate_bins:
        resolved_dir = bin_dir.resolve()
        if resolved_dir in seen:
            continue
        seen.add(resolved_dir)
        javac_bin = resolved_dir / "javac"
        java_bin = resolved_dir / "java"
        if not (javac_bin.is_file() and java_bin.is_file()):
            continue
        probe = subprocess.run(
            [str(javac_bin), "-version"],
            capture_output=True,
            text=True,
            check=False,
        )
        if probe.returncode == 0:
            return javac_bin, java_bin

    raise RunnerError(
        "No working JDK (javac/java) found. Install OpenJDK 21 or pass java_home / set JAVA_HOME."
    )


def _java_field_spec_literal(field: FieldSpec) -> str:
    return (
        f'new FieldDef("{field.name}", "{field.kind.value}", '
        f"{field.int_digits}, {field.frac_digits}, {field.length}, "
        f"{'true' if field.signed else 'false'}, {field.wire_length}, "
        f"{'true' if field.is_filler else 'false'})"
    )


def _build_java_harness(
    contract: ModuleContract,
    target_class: str,
    package_name: str | None,
) -> str:
    import_line = f"import {package_name}.{target_class};\n" if package_name else ""
    in_defs = ",\n            ".join(
        _java_field_spec_literal(f) for f in contract.input_record.flat_fields
    )
    out_defs = ",\n            ".join(
        _java_field_spec_literal(f) for f in contract.output_record.flat_fields
    )
    in_wire_len = contract.input_record.wire_length

    return f"""import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
{import_line}
public final class CobolParityHarness {{
    private record FieldDef(
        String name,
        String kind,
        int intDigits,
        int fracDigits,
        int length,
        boolean signed,
        int wireLength,
        boolean isFiller
    ) {{}}

    private static final List<FieldDef> INPUT_FIELDS = List.of(
            {in_defs}
    );

    private static final List<FieldDef> OUTPUT_FIELDS = List.of(
            {out_defs}
    );

    private static final int INPUT_WIRE_LEN = {in_wire_len};

    public static void main(String[] args) throws IOException {{
        if (args.length != 2) {{
            throw new IllegalArgumentException("Expected <in.dat> <out.dat>");
        }}
        List<String> lines = Files.readAllLines(Path.of(args[0]), StandardCharsets.UTF_8);
        List<String> outLines = new ArrayList<>(lines.size());

        for (String line : lines) {{
            if (line.isEmpty()) {{
                continue;
            }}
            if (!line.endsWith("|") || line.length() != INPUT_WIRE_LEN + 1) {{
                throw new IllegalArgumentException(
                    "Invalid wire input line length " + line.length() + ", expected " + (INPUT_WIRE_LEN + 1)
                );
            }}
            String payload = line.substring(0, INPUT_WIRE_LEN);
            Map<String, Object> inputMap = decodeRecord(payload);
            Map<String, Object> outputMap = {target_class}.execute(inputMap);
            if (outputMap == null) {{
                throw new IllegalStateException("{target_class}.execute returned null");
            }}
            outLines.add(encodeRecord(outputMap));
        }}

        Files.write(Path.of(args[1]), outLines, StandardCharsets.UTF_8);
    }}

    private static Map<String, Object> decodeRecord(String payload) {{
        Map<String, Object> map = new LinkedHashMap<>();
        int offset = 0;
        for (FieldDef f : INPUT_FIELDS) {{
            String slice = payload.substring(offset, offset + f.wireLength());
            offset += f.wireLength();
            if (f.isFiller()) {{
                continue;
            }}
            if ("{PicKind.ALPHANUMERIC.value}".equals(f.kind())) {{
                map.put(f.name(), slice);
            }} else {{
                BigDecimal raw = new BigDecimal(slice);
                map.put(f.name(), f.fracDigits() > 0 ? raw.movePointLeft(f.fracDigits()) : raw);
            }}
        }}
        return map;
    }}

    private static String encodeRecord(Map<String, Object> map) {{
        StringBuilder sb = new StringBuilder();
        for (FieldDef f : OUTPUT_FIELDS) {{
            if (f.isFiller()) {{
                if ("{PicKind.ALPHANUMERIC.value}".equals(f.kind())) {{
                    for (int i = 0; i < f.length(); i++) {{
                        sb.append(' ');
                    }}
                }} else {{
                    if (f.signed()) {{
                        sb.append('+');
                    }}
                    int total = f.intDigits() + f.fracDigits();
                    for (int i = 0; i < total; i++) {{
                        sb.append('0');
                    }}
                }}
                continue;
            }}
            if (!map.containsKey(f.name())) {{
                throw new IllegalArgumentException("Missing output field: " + f.name());
            }}
            Object val = map.get(f.name());
            if ("{PicKind.ALPHANUMERIC.value}".equals(f.kind())) {{
                String text = val == null ? "" : val.toString();
                if (text.length() > f.length()) {{
                    throw new IllegalArgumentException(
                        "Field " + f.name() + " exceeds length " + f.length() + ": " + text
                    );
                }}
                sb.append(text);
                for (int i = text.length(); i < f.length(); i++) {{
                    sb.append(' ');
                }}
            }} else {{
                if (val == null) {{
                    throw new IllegalArgumentException("Numeric output field cannot be null: " + f.name());
                }}
                BigDecimal dec = (val instanceof BigDecimal bd) ? bd : new BigDecimal(val.toString());
                BigDecimal scaled = dec.setScale(f.fracDigits(), RoundingMode.UNNECESSARY);
                if (!f.signed() && scaled.signum() < 0) {{
                    throw new IllegalArgumentException(
                        "Unsigned field " + f.name() + " cannot be negative: " + scaled
                    );
                }}
                if (f.signed()) {{
                    sb.append(scaled.signum() < 0 ? '-' : '+');
                }}
                String digits = scaled.abs().movePointRight(f.fracDigits()).toBigIntegerExact().toString();
                int totalDigits = f.intDigits() + f.fracDigits();
                if (digits.length() > totalDigits) {{
                    throw new IllegalArgumentException(
                        "Field " + f.name() + " overflows " + totalDigits + " digits: " + scaled
                    );
                }}
                for (int i = digits.length(); i < totalDigits; i++) {{
                    sb.append('0');
                }}
                sb.append(digits);
            }}
        }}
        sb.append('|');
        return sb.toString();
    }}
}}
"""


class JavaRunner(Runner):
    """Compiles and executes a candidate Java class in a single JVM batch with caching."""

    def __init__(
        self,
        source_path: Path,
        class_name: str | None = None,
        java_home: Path | None = None,
    ) -> None:
        self.source_path = Path(source_path).resolve()
        self.class_name = class_name or self.source_path.stem
        self.java_home = java_home
        self._cache_dir: Path | None = None
        self._compiled: dict[str, tuple[Path, str, bool]] = {}
        atexit.register(self.close)

    def close(self) -> None:
        if self._cache_dir is not None and self._cache_dir.exists():
            shutil.rmtree(self._cache_dir, ignore_errors=True)
        self._cache_dir = None
        self._compiled.clear()

    def _ensure_cache_dir(self) -> Path:
        if self._cache_dir is None or not self._cache_dir.exists():
            self._cache_dir = Path(tempfile.mkdtemp(prefix="cobol_parity_java_cache_"))
        return self._cache_dir

    def _compile_classes(self, contract: ModuleContract, force_harness: bool = False) -> tuple[Path, str, bool]:
        if not self.source_path.exists():
            raise RunnerError(f"Java source file not found: {self.source_path}")

        source_text = self.source_path.read_text(encoding="utf-8")
        has_main = bool(_MAIN_METHOD_RE.search(source_text))
        use_standalone_main = (
            contract.mode == ExecutionMode.FILE_IO and has_main and not force_harness
        )

        pkg_match = _PACKAGE_RE.search(source_text)
        package_name = pkg_match.group(1) if pkg_match else None
        fq_class = f"{package_name}.{self.class_name}" if package_name else self.class_name

        key_material = (
            f"{use_standalone_main}|{contract.input_record.name}|{contract.output_record.name}|"
            f"{self.class_name}|{hashlib.sha256(source_text.encode('utf-8')).hexdigest()}"
        )
        cache_key = hashlib.sha256(key_material.encode("utf-8")).hexdigest()[:16]
        if cache_key in self._compiled:
            classes_dir, main_cls, standalone = self._compiled[cache_key]
            if classes_dir.exists():
                return classes_dir, main_cls, standalone

        javac_bin, _ = _resolve_java_tools(self.java_home)
        build_dir = self._ensure_cache_dir() / cache_key
        classes_dir = build_dir / "classes"
        classes_dir.mkdir(parents=True, exist_ok=True)

        sources = [str(self.source_path)]
        if use_standalone_main:
            main_class = fq_class
        else:
            harness_path = build_dir / "CobolParityHarness.java"
            harness_path.write_text(
                _build_java_harness(contract, self.class_name, package_name),
                encoding="utf-8",
            )
            sources.append(str(harness_path))
            main_class = "CobolParityHarness"

        compile_res = subprocess.run(
            [str(javac_bin), "-d", str(classes_dir), *sources],
            cwd=build_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        if compile_res.returncode != 0:
            raise RunnerError(
                f"Java compilation failed (exit {compile_res.returncode}):\n"
                f"STDOUT:\n{compile_res.stdout}\nSTDERR:\n{compile_res.stderr}"
            )

        entry = (classes_dir, main_class, use_standalone_main)
        self._compiled[cache_key] = entry
        return entry

    def run_files(
        self,
        contract: ModuleContract,
        input_datasets: dict[str, list[dict[str, Any]]],
    ) -> dict[str, list[dict[str, Any]]]:
        if contract.mode != ExecutionMode.FILE_IO:
            raise RunnerError("run_files is only valid for FILE_IO contracts")
        if not contract.input_files or not contract.output_files:
            raise RunnerError("FILE_IO contract must declare input_files and output_files")

        _, java_bin = _resolve_java_tools(self.java_home)
        classes_dir, main_class, standalone = self._compile_classes(contract)
        if not standalone:
            # Support execute(Map)-style Java candidate on single primary file
            primary_in = contract.input_files[0].dd_name
            primary_out = contract.output_files[0].dd_name
            rows = input_datasets.get(primary_in, [])
            return {primary_out: self._run_execute_harness(contract, rows, classes_dir, java_bin)}

        with tempfile.TemporaryDirectory(prefix="cobol_parity_java_file_") as tmp:
            run_dir = Path(tmp)
            env = os.environ.copy()

            for fb in contract.input_files:
                file_path = run_dir / f"{fb.dd_name}.in"
                rows = input_datasets.get(fb.dd_name, [])
                _write_native_file(file_path, fb, rows, contract.sign_encoding)
                env[f"DD_{fb.dd_name}"] = str(file_path)

            out_paths: dict[str, Path] = {}
            for fb in contract.output_files:
                file_path = run_dir / f"{fb.dd_name}.out"
                out_paths[fb.dd_name] = file_path
                env[f"DD_{fb.dd_name}"] = str(file_path)

            run_res = run_program(
                [str(java_bin), "-cp", str(classes_dir), main_class],
                cwd=run_dir,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            if run_res.returncode != 0:
                raise RunnerError(
                    f"Java FILE_IO runner exited with {run_res.returncode}:\n"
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

    def _run_execute_harness(
        self,
        contract: ModuleContract,
        inputs: list[dict[str, Any]],
        classes_dir: Path,
        java_bin: Path,
    ) -> list[dict[str, Any]]:
        if not inputs:
            return []

        with tempfile.TemporaryDirectory(prefix="cobol_parity_java_") as tmp:
            workdir = Path(tmp)
            in_lines = [encode_record(contract.input_record, row) for row in inputs]
            in_path = workdir / "in.dat"
            out_path = workdir / "out.dat"
            in_path.write_text("\n".join(in_lines) + "\n", encoding="utf-8")

            run_res = run_program(
                [
                    str(java_bin),
                    "-cp",
                    str(classes_dir),
                    "CobolParityHarness",
                    str(in_path),
                    str(out_path),
                ],
                cwd=workdir,
                capture_output=True,
                text=True,
                check=False,
            )
            if run_res.returncode != 0:
                raise RunnerError(
                    f"Java runner exited with {run_res.returncode}:\n"
                    f"STDOUT:\n{run_res.stdout}\nSTDERR:\n{run_res.stderr}"
                )

            if not out_path.exists():
                raise RunnerError("Java runner did not produce out.dat")

            raw_lines = out_path.read_text(encoding="utf-8").splitlines()
            if len(raw_lines) != len(inputs):
                raise RunnerError(
                    f"Java output line count mismatch: expected {len(inputs)}, got {len(raw_lines)}"
                )

            return [decode_record(contract.output_record, line) for line in raw_lines]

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
            return self.run_files(contract, {primary_in: inputs})[primary_out]

        if not inputs:
            return []

        _, java_bin = _resolve_java_tools(self.java_home)
        classes_dir, _, _ = self._compile_classes(contract, force_harness=True)
        return self._run_execute_harness(contract, inputs, classes_dir, java_bin)
