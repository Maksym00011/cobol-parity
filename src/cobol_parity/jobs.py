"""Batch-job verification: unmodified COBOL programs with multiple datasets.

A *job* is one run of a batch program the way it runs on the mainframe: it reads
and writes several datasets (sequential files and VSAM-style indexed files),
receives a JCL ``PARM`` string and may abend.  One *scenario* is a complete set
of input datasets; the legacy program and the candidate translation each run
the scenario once and every output dataset (including indexed files opened
I-O) is compared record by record and field by field.

Candidate (Java) protocol:

* ``DD_<NAME>`` environment variables hold dataset paths.  Every dataset handed
  to the candidate is a flat file of fixed-length records without separators.
  Indexed inputs are sorted by primary key.
* Datasets with direction ``io`` must be rewritten in place with their final
  content (any order: indexed datasets are compared in primary-key order).
* ``PARITY_PARM`` holds the JCL PARM text, ``PARITY_NOW`` the frozen clock
  (ISO-8601, e.g. ``2022-07-18T10:30:00``).
* An abend is signalled by exiting with status 16 after printing
  ``PARITY-ABEND U<code>`` to stderr.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from cobol_parity.codec import decode_native_record, encode_native_record
from cobol_parity.contract import FieldSpec, PicKind, RecordSpec
from cobol_parity.runner import RunnerError

ABEND_EXIT_CODE = 16
_ABEND_RE = re.compile(r"PARITY-ABEND U\+?0*(\d+)")
_VALID_DIRECTIONS = {"input", "output", "io"}
_VALID_ORGS = {"sequential", "indexed"}


# --------------------------------------------------------------------------- #
# Contract
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class KeySpec:
    """Byte range of an indexed-file key inside the record."""

    offset: int
    length: int
    duplicates: bool = False


@dataclass(frozen=True)
class DatasetSpec:
    """One DD dataset used by the batch program."""

    dd_name: str
    direction: str
    organization: str
    record: RecordSpec
    keys: tuple[KeySpec, ...] = ()

    @property
    def record_length(self) -> int:
        return self.record.native_byte_length

    @property
    def primary_key(self) -> KeySpec | None:
        return self.keys[0] if self.keys else None

    @property
    def is_input(self) -> bool:
        return self.direction in {"input", "io"}

    @property
    def is_result(self) -> bool:
        return self.direction in {"output", "io"}


@dataclass(frozen=True)
class FieldRule:
    """Per-field comparison override."""

    prefix: int | None = None  # compare only the first N characters
    ignore: bool = False


@dataclass(frozen=True)
class JobContract:
    name: str
    program_id: str
    source_path: Path
    copybook_dirs: tuple[Path, ...]
    datasets: tuple[DatasetSpec, ...]
    parm: str | None = None
    frozen_clock: str | None = None  # ISO-8601 local time, seconds precision
    sign_encoding: str = "ascii"
    field_rules: dict[str, FieldRule] = field(default_factory=dict)
    timeout_seconds: float = 60.0
    # Optional sections read by other modules (job_coverage, scenario_gen).
    coverage_config: dict[str, Any] = field(default_factory=dict)
    generator_config: dict[str, Any] = field(default_factory=dict)
    contract_path: Path | None = None

    def dataset(self, dd_name: str) -> DatasetSpec:
        for ds in self.datasets:
            if ds.dd_name == dd_name:
                return ds
        raise KeyError(dd_name)


def _field_offsets(record: RecordSpec) -> dict[str, tuple[int, int]]:
    offsets: dict[str, tuple[int, int]] = {}
    pos = 0
    for f in record.flat_fields:
        offsets.setdefault(f.name, (pos, f.native_byte_length))
        pos += f.native_byte_length
    return offsets


def _resolve_key(record: RecordSpec, raw: Any) -> KeySpec:
    """Key given as a field name, a list of contiguous field names, or offset/length."""
    duplicates = False
    if isinstance(raw, dict) and "offset" in raw:
        return KeySpec(int(raw["offset"]), int(raw["length"]), bool(raw.get("duplicates", False)))
    if isinstance(raw, dict):
        duplicates = bool(raw.get("duplicates", False))
        raw = raw["fields"]
    names = [raw] if isinstance(raw, str) else list(raw)
    offsets = _field_offsets(record)
    start: int | None = None
    end: int | None = None
    for name in names:
        key = str(name).upper()
        if key not in offsets:
            raise ValueError(f"Key field {key!r} not found in record {record.name}")
        off, length = offsets[key]
        if start is None:
            start = off
        elif off != end:
            raise ValueError(f"Key fields {names} are not contiguous in record {record.name}")
        end = off + length
    assert start is not None and end is not None
    return KeySpec(start, end - start, duplicates)


def load_job_contract(path: Path) -> JobContract:
    from cobol_parity.copybook import parse_copybook

    contract_path = Path(path).resolve()
    base = contract_path.parent
    raw = yaml.safe_load(contract_path.read_text(encoding="utf-8"))

    copybook_dirs = tuple((base / str(d)).resolve() for d in raw.get("copybook_dirs", []))
    records: dict[str, RecordSpec] = {}
    for cpy in raw.get("copybooks", []):
        cpy_path = (base / str(cpy)).resolve()
        records.update(parse_copybook(cpy_path.read_text(encoding="utf-8")))

    datasets: list[DatasetSpec] = []
    for raw_ds in raw["datasets"]:
        rec_name = str(raw_ds["record"]).upper()
        if rec_name not in records:
            raise ValueError(f"Record {rec_name!r} not found in contract copybooks")
        record = records[rec_name]
        direction = str(raw_ds["direction"]).lower()
        organization = str(raw_ds.get("organization", "sequential")).lower()
        if direction not in _VALID_DIRECTIONS:
            raise ValueError(f"Unsupported direction {direction!r}")
        if organization not in _VALID_ORGS:
            raise ValueError(f"Unsupported organization {organization!r}")
        keys: list[KeySpec] = []
        if organization == "indexed":
            keys.append(_resolve_key(record, raw_ds["key"]))
            keys.extend(_resolve_key(record, k) for k in raw_ds.get("alternate_keys", []))
        datasets.append(
            DatasetSpec(
                dd_name=str(raw_ds["dd_name"]).upper(),
                direction=direction,
                organization=organization,
                record=record,
                keys=tuple(keys),
            )
        )

    rules: dict[str, FieldRule] = {}
    for fname, rule in (raw.get("compare", {}).get("fields") or {}).items():
        rules[str(fname).upper()] = FieldRule(
            prefix=rule.get("prefix"), ignore=bool(rule.get("ignore", False))
        )

    sign_encoding = str(raw.get("sign_encoding", "ascii")).lower()
    if sign_encoding not in {"ascii", "ebcdic"}:
        raise ValueError(f"Unsupported sign_encoding {sign_encoding!r}")

    return JobContract(
        name=str(raw["name"]),
        program_id=str(raw["program_id"]).upper(),
        source_path=(base / str(raw["source"])).resolve(),
        copybook_dirs=copybook_dirs,
        datasets=tuple(datasets),
        parm=None if raw.get("parm") is None else str(raw["parm"]),
        frozen_clock=raw.get("frozen_clock"),
        sign_encoding=sign_encoding,
        field_rules=rules,
        timeout_seconds=float(raw.get("timeout_seconds", 60)),
        coverage_config=dict(raw.get("coverage") or {}),
        generator_config=dict(raw.get("generator") or {}),
        contract_path=contract_path,
    )


# --------------------------------------------------------------------------- #
# Encoding helpers
# --------------------------------------------------------------------------- #

Scenario = dict[str, list[dict[str, Any]]]


def encode_dataset(ds: DatasetSpec, rows: list[dict[str, Any]], sign_encoding: str) -> list[bytes]:
    recs = [encode_native_record(ds.record, row, sign_encoding=sign_encoding) for row in rows]
    for rec in recs:
        if len(rec) != ds.record_length:
            raise ValueError(f"{ds.dd_name}: encoded record has {len(rec)} bytes")
    return recs


def split_records(ds: DatasetSpec, raw: bytes) -> list[bytes]:
    n = ds.record_length
    if len(raw) % n != 0:
        raise RunnerError(f"{ds.dd_name}: {len(raw)} bytes is not a multiple of record length {n}")
    return [raw[i : i + n] for i in range(0, len(raw), n)]


def sort_by_primary_key(ds: DatasetSpec, recs: list[bytes]) -> list[bytes]:
    key = ds.primary_key
    if key is None:
        return recs
    return sorted(recs, key=lambda r: r[key.offset : key.offset + key.length])


def _check_unique_keys(ds: DatasetSpec, recs: list[bytes]) -> None:
    for i, key in enumerate(ds.keys):
        if key.duplicates:
            continue
        seen = Counter(r[key.offset : key.offset + key.length] for r in recs)
        dups = [k for k, c in seen.items() if c > 1]
        if dups:
            kind = "primary" if i == 0 else f"alternate #{i}"
            raise ValueError(f"{ds.dd_name}: duplicate {kind} key values in scenario: {dups[:3]}")


# --------------------------------------------------------------------------- #
# Runners
# --------------------------------------------------------------------------- #


@dataclass
class JobResult:
    outputs: dict[str, list[bytes]]
    return_code: int
    abend_code: int | None
    timed_out: bool
    stdout: str
    stderr: str
    # Datasets whose size is not a whole number of records: DD name -> size in bytes.
    malformed: dict[str, int] = field(default_factory=dict)

    @property
    def abended(self) -> bool:
        return self.abend_code is not None


def _parse_abend(return_code: int, stderr: str) -> int | None:
    match = _ABEND_RE.search(stderr)
    if match:
        return int(match.group(1))
    if return_code == ABEND_EXIT_CODE:
        return 0
    return None


def _emit(lines: list[str], text: str) -> None:
    lines.append("       " + text)


def _build_indexed_utility(name: str, mode: str, ds: DatasetSpec) -> str:
    """COBOL program that loads (sequential -> indexed) or unloads a dataset."""
    reclen = ds.record_length
    out: list[str] = []
    e = lambda s: _emit(out, s)  # noqa: E731
    e("IDENTIFICATION DIVISION.")
    e(f"PROGRAM-ID. {name}.")
    e("ENVIRONMENT DIVISION.")
    e("INPUT-OUTPUT SECTION.")
    e("FILE-CONTROL.")
    e("    SELECT SEQ-FILE ASSIGN TO SEQFILE")
    e("        ORGANIZATION IS SEQUENTIAL")
    e("        FILE STATUS IS WS-SEQ-ST.")
    e("    SELECT IDX-FILE ASSIGN TO IDXFILE")
    e("        ORGANIZATION IS INDEXED")
    e("        ACCESS MODE IS DYNAMIC")
    e("        RECORD KEY IS IDX-K0")
    for i, key in enumerate(ds.keys[1:], start=1):
        e(f"        ALTERNATE RECORD KEY IS IDX-K{i}" + (" WITH DUPLICATES" if key.duplicates else ""))
    e("        FILE STATUS IS WS-IDX-ST.")
    e("DATA DIVISION.")
    e("FILE SECTION.")
    e("FD SEQ-FILE.")
    e(f"01 SEQ-REC PIC X({reclen}).")
    e("FD IDX-FILE.")
    e(f"01 IDX-REC PIC X({reclen}).")
    for i, key in enumerate(ds.keys):
        e(f"01 IDX-R{i}.")
        if key.offset:
            e(f"    05 FILLER PIC X({key.offset}).")
        e(f"    05 IDX-K{i} PIC X({key.length}).")
        rest = reclen - key.offset - key.length
        if rest:
            e(f"    05 FILLER PIC X({rest}).")
    e("WORKING-STORAGE SECTION.")
    e("01 WS-SEQ-ST PIC XX.")
    e("01 WS-IDX-ST PIC XX.")
    e("01 WS-EOF PIC X VALUE 'N'.")
    e("PROCEDURE DIVISION.")
    if mode == "load":
        e("    OPEN INPUT SEQ-FILE OUTPUT IDX-FILE")
        e("    PERFORM UNTIL WS-EOF = 'Y'")
        e("        READ SEQ-FILE")
        e("            AT END MOVE 'Y' TO WS-EOF")
        e("            NOT AT END")
        e("                WRITE IDX-REC FROM SEQ-REC")
        e("                IF WS-IDX-ST NOT = '00'")
        e("                    DISPLAY 'PARITY-LOAD-ERROR ' WS-IDX-ST")
        e("                        UPON SYSERR")
        e("                    MOVE 8 TO RETURN-CODE")
        e("                    STOP RUN")
        e("                END-IF")
        e("        END-READ")
        e("    END-PERFORM")
    else:
        e("    OPEN INPUT IDX-FILE OUTPUT SEQ-FILE")
        e("    PERFORM UNTIL WS-EOF = 'Y'")
        e("        READ IDX-FILE NEXT RECORD")
        e("            AT END MOVE 'Y' TO WS-EOF")
        e("            NOT AT END WRITE SEQ-REC FROM IDX-REC")
        e("        END-READ")
        e("    END-PERFORM")
    e("    CLOSE SEQ-FILE IDX-FILE")
    e("    STOP RUN.")
    return "\n".join(out) + "\n"


def _build_driver(contract: JobContract) -> str:
    """Main program that passes the JCL PARM (halfword length + text) like z/OS does."""
    out: list[str] = []
    e = lambda s: _emit(out, s)  # noqa: E731
    e("IDENTIFICATION DIVISION.")
    e("PROGRAM-ID. PARITYDRV.")
    e("DATA DIVISION.")
    e("WORKING-STORAGE SECTION.")
    e("01 WS-LEN-TXT PIC 9(3) VALUE 0.")
    e("01 PARM-AREA.")
    e("   05 PARM-LEN  PIC S9(4) COMP.")
    e("   05 PARM-DATA PIC X(100) VALUE SPACES.")
    e("PROCEDURE DIVISION.")
    if contract.parm is not None:
        e("    ACCEPT PARM-DATA FROM ENVIRONMENT 'PARITY_PARM'")
        e("    ACCEPT WS-LEN-TXT FROM ENVIRONMENT 'PARITY_PARM_LEN'")
        e("    MOVE WS-LEN-TXT TO PARM-LEN")
        e(f"    CALL '{contract.program_id}' USING PARM-AREA")
    else:
        e(f"    CALL '{contract.program_id}'")
    e("    STOP RUN.")
    return "\n".join(out) + "\n"


_CEE3ABD_STUB = """\
       IDENTIFICATION DIVISION.
       PROGRAM-ID. CEE3ABD.
       DATA DIVISION.
       LINKAGE SECTION.
       01 L-ABCODE PIC S9(9) BINARY.
       01 L-TIMING PIC S9(9) BINARY.
       PROCEDURE DIVISION USING L-ABCODE L-TIMING.
           DISPLAY 'PARITY-ABEND U' L-ABCODE UPON SYSERR
           MOVE 16 TO RETURN-CODE
           STOP RUN.
"""


def _run(cmd: list[str], cwd: Path, env: dict[str, str], timeout: float) -> tuple[int, str, str, bool]:
    try:
        res = subprocess.run(
            cmd, cwd=cwd, env=env, capture_output=True, text=True, errors="replace", timeout=timeout,
            check=False,
        )
        return res.returncode, res.stdout, res.stderr, False
    except subprocess.TimeoutExpired as exc:
        def _txt(v: Any) -> str:
            return v.decode("utf-8", "replace") if isinstance(v, bytes) else (v or "")

        return -1, _txt(exc.stdout), _txt(exc.stderr), True


class _CachedBuildMixin:
    def _init_cache(self) -> None:
        self._cache_dir = Path(tempfile.mkdtemp(prefix="cobol_parity_job_"))

    def close(self) -> None:
        shutil.rmtree(self._cache_dir, ignore_errors=True)

    def __enter__(self):  # type: ignore[no-untyped-def]
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


class CobolJobRunner(_CachedBuildMixin):
    """Runs an unmodified COBOL batch program under GnuCOBOL."""

    def __init__(self, contract: JobContract, cobc: str = "cobc", coverage: bool = False) -> None:
        self.contract = contract
        resolved = shutil.which(cobc)
        if resolved is None:
            raise RunnerError(f"GnuCOBOL compiler not found: {cobc!r}")
        self.cobc = resolved
        self.coverage = coverage
        self._init_cache()
        self._program = self._compile_program()
        self._utilities: dict[tuple[str, str], Path] = {}

    def _cobc(self, sources: list[Path], out: Path, extra: list[str] | None = None) -> None:
        cmd = [self.cobc, "-x", "-std=ibm", *(extra or [])]
        if self.contract.sign_encoding == "ebcdic":
            cmd.append("-fsign=EBCDIC")
        for d in self.contract.copybook_dirs:
            cmd.extend(["-I", str(d)])
        cmd.extend(["-o", str(out), *map(str, sources)])
        res = subprocess.run(cmd, cwd=self._cache_dir, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise RunnerError(f"GnuCOBOL compilation failed:\n{res.stdout}\n{res.stderr}")

    def _compile_program(self) -> Path:
        driver = self._cache_dir / "PARITYDRV.cbl"
        driver.write_text(_build_driver(self.contract), encoding="ascii")
        stub = self._cache_dir / "CEE3ABD.cbl"
        stub.write_text(_CEE3ABD_STUB, encoding="ascii")
        out = self._cache_dir / "job"
        # Coverage uses GnuCOBOL statement tracing rather than gcov: gcov attributes the
        # runtime's implicit CLOSE after an abend to COBOL lines that never ran.
        self._cobc([driver, self.contract.source_path, stub], out, ["-ftraceall"] if self.coverage else None)
        self._hits: Counter[int] = Counter()
        return out

    def reset_coverage(self) -> None:
        self._hits = Counter()

    def line_hits(self) -> dict[int, int]:
        """Accumulated count of statements started on each source line (coverage builds only)."""
        if not self.coverage:
            raise RunnerError("line_hits() needs CobolJobRunner(coverage=True)")
        return dict(self._hits)

    def _collect_trace(self, trace_path: Path) -> None:
        self.last_run_hits: Counter[int] = Counter()
        if not trace_path.exists():
            return
        program = self.contract.program_id
        pattern = re.compile(rf"^Program-Id:\s+{re.escape(program)}\s+(.*?)\s+Line:\s+(\d+)\s*$")
        with trace_path.open(encoding="latin-1") as fh:
            for raw in fh:
                m = pattern.match(raw)
                if m and not m.group(1).startswith("Entry:"):
                    self.last_run_hits[int(m.group(2))] += 1
        self._hits.update(self.last_run_hits)

    def _utility(self, ds: DatasetSpec, mode: str) -> Path:
        cache_key = (ds.dd_name, mode)
        if cache_key not in self._utilities:
            digest = hashlib.sha256(repr((ds.record_length, ds.keys)).encode()).hexdigest()[:8]
            name = f"P{mode[0].upper()}{digest}".upper()
            src = self._cache_dir / f"{name}.cbl"
            src.write_text(_build_indexed_utility(name, mode, ds), encoding="ascii")
            out = self._cache_dir / name
            self._cobc([src], out)
            self._utilities[cache_key] = out
        return self._utilities[cache_key]

    def run(self, scenario: Scenario) -> JobResult:
        c = self.contract
        with tempfile.TemporaryDirectory(prefix="cobol_parity_jobrun_") as tmp:
            run_dir = Path(tmp)
            env = os.environ.copy()
            paths: dict[str, Path] = {}
            for ds in c.datasets:
                path = run_dir / f"{ds.dd_name}.dat"
                paths[ds.dd_name] = path
                env[f"DD_{ds.dd_name}"] = str(path)
                if not ds.is_input:
                    continue
                recs = encode_dataset(ds, scenario.get(ds.dd_name, []), c.sign_encoding)
                if ds.organization == "indexed":
                    _check_unique_keys(ds, recs)
                    staging = run_dir / f"{ds.dd_name}.load"
                    staging.write_bytes(b"".join(recs))
                    load_env = dict(env, SEQFILE=str(staging), IDXFILE=str(path))
                    rc, so, se, _ = _run([str(self._utility(ds, "load"))], run_dir, load_env, c.timeout_seconds)
                    if rc != 0:
                        raise RunnerError(f"Loading indexed dataset {ds.dd_name} failed (rc={rc}): {se or so}")
                else:
                    path.write_bytes(b"".join(recs))

            if c.parm is not None:
                env["PARITY_PARM"] = c.parm
                env["PARITY_PARM_LEN"] = str(len(c.parm))
            if c.frozen_clock:
                env["COB_CURRENT_DATE"] = c.frozen_clock.replace("-", "/").replace("T", " ")

            trace_path = run_dir / "parity.trace"
            if self.coverage:
                env["COB_SET_TRACE"] = "Y"
                env["COB_TRACE_FILE"] = str(trace_path)
            rc, stdout, stderr, timed_out = _run([str(self._program)], run_dir, env, c.timeout_seconds)
            if self.coverage:
                self._collect_trace(trace_path)

            outputs: dict[str, list[bytes]] = {}
            for ds in c.datasets:
                if not ds.is_result:
                    continue
                path = paths[ds.dd_name]
                if ds.organization == "indexed":
                    unload = run_dir / f"{ds.dd_name}.unload"
                    unload_env = dict(env, SEQFILE=str(unload), IDXFILE=str(path))
                    urc, so, se, _ = _run([str(self._utility(ds, "unload"))], run_dir, unload_env, c.timeout_seconds)
                    if urc != 0:
                        raise RunnerError(f"Unloading indexed dataset {ds.dd_name} failed: {se or so}")
                    raw = unload.read_bytes() if unload.exists() else b""
                else:
                    raw = path.read_bytes() if path.exists() else b""
                outputs[ds.dd_name] = sort_by_primary_key(ds, split_records(ds, raw))

            return JobResult(
                outputs=outputs,
                return_code=rc,
                abend_code=_parse_abend(rc, stderr),
                timed_out=timed_out,
                stdout=stdout,
                stderr=stderr,
            )


class JavaJobRunner(_CachedBuildMixin):
    """Runs a single-file Java translation following the job protocol."""

    def __init__(self, contract: JobContract, source_path: Path, java_home: Path | None = None) -> None:
        from cobol_parity.runners.java import _resolve_java_tools

        self.contract = contract
        self.source_path = Path(source_path).resolve()
        self.javac, self.java = _resolve_java_tools(java_home)
        self._init_cache()
        self._classes = self._cache_dir / "classes"
        self._classes.mkdir()
        res = subprocess.run(
            [str(self.javac), "-encoding", "UTF-8", "-d", str(self._classes), str(self.source_path)],
            capture_output=True, text=True, check=False,
        )
        if res.returncode != 0:
            raise RunnerError(f"Java compilation failed:\n{res.stdout}\n{res.stderr}")
        self.main_class = self.source_path.stem

    def run(self, scenario: Scenario) -> JobResult:
        c = self.contract
        with tempfile.TemporaryDirectory(prefix="cobol_parity_javajob_") as tmp:
            run_dir = Path(tmp)
            env = os.environ.copy()
            paths: dict[str, Path] = {}
            for ds in c.datasets:
                path = run_dir / f"{ds.dd_name}.dat"
                paths[ds.dd_name] = path
                env[f"DD_{ds.dd_name}"] = str(path)
                if ds.is_input:
                    recs = encode_dataset(ds, scenario.get(ds.dd_name, []), c.sign_encoding)
                    if ds.organization == "indexed":
                        _check_unique_keys(ds, recs)
                    path.write_bytes(b"".join(sort_by_primary_key(ds, recs)))
            if c.parm is not None:
                env["PARITY_PARM"] = c.parm
            if c.frozen_clock:
                env["PARITY_NOW"] = c.frozen_clock

            cmd = [str(self.java), "-cp", str(self._classes), self.main_class]
            rc, stdout, stderr, timed_out = _run(cmd, run_dir, env, c.timeout_seconds)

            outputs: dict[str, list[bytes]] = {}
            malformed: dict[str, int] = {}
            for ds in c.datasets:
                if ds.is_result:
                    path = paths[ds.dd_name]
                    raw = path.read_bytes() if path.exists() else b""
                    if len(raw) % ds.record_length:
                        # A finding about the candidate, not a reason to stop the run.
                        malformed[ds.dd_name] = len(raw)
                        outputs[ds.dd_name] = []
                        continue
                    outputs[ds.dd_name] = sort_by_primary_key(ds, split_records(ds, raw))
            return JobResult(
                outputs=outputs,
                return_code=rc,
                abend_code=_parse_abend(rc, stderr),
                timed_out=timed_out,
                stdout=stdout,
                stderr=stderr,
                malformed=malformed,
            )


# --------------------------------------------------------------------------- #
# Comparison
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class JobDiff:
    scenario_index: int
    dataset: str
    record_index: int | None
    field_name: str
    expected: Any
    actual: Any
    reason: str

    @property
    def cluster_key(self) -> tuple[str, str, str]:
        return (self.dataset, self.field_name, self.reason.split(":")[0])


def _iter_fields(record: RecordSpec) -> list[tuple[FieldSpec, int, int]]:
    out = []
    pos = 0
    for idx, f in enumerate(record.flat_fields):
        out.append((f, pos, idx))
        pos += f.native_byte_length
    return out


def _decode_one(f: FieldSpec, raw: bytes, sign_encoding: str) -> Any:
    from cobol_parity.codec import decode_native_field

    try:
        return decode_native_field(f, raw, sign_encoding=sign_encoding)
    except Exception:  # noqa: BLE001 - undecodable bytes are themselves a finding
        return None


def compare_records(
    contract: JobContract, ds: DatasetSpec, scenario_index: int, rec_index: int, exp: bytes, act: bytes
) -> list[JobDiff]:
    diffs: list[JobDiff] = []
    for f, off, idx in _iter_fields(ds.record):
        name = f.name if not f.is_filler else f"FILLER@{off}"
        rule = contract.field_rules.get(f.name, FieldRule())
        if rule.ignore:
            continue
        eb = exp[off : off + f.native_byte_length]
        ab = act[off : off + f.native_byte_length]
        if rule.prefix is not None:
            eb, ab = eb[: rule.prefix], ab[: rule.prefix]
        if eb == ab:
            continue
        if f.kind == PicKind.ALPHANUMERIC or rule.prefix is not None:
            e_txt, a_txt = eb.decode("latin-1"), ab.decode("latin-1")
            if not (e_txt.isprintable() and a_txt.isprintable()):
                reason = "non-printable bytes differ"
            elif e_txt.rstrip() == a_txt.rstrip():
                reason = "trailing spaces differ"
            else:
                reason = "text differs"
            diffs.append(JobDiff(scenario_index, ds.dd_name, rec_index, name, e_txt, a_txt, reason))
            continue
        ev = _decode_one(f, eb, contract.sign_encoding)
        av = _decode_one(f, ab, contract.sign_encoding)
        if av is None:
            reason = "undecodable candidate value"
        elif ev == av:
            reason = "same value, different encoding"
        else:
            reason = f"numeric delta: {Decimal(av) - Decimal(ev)}"
        diffs.append(JobDiff(scenario_index, ds.dd_name, rec_index, name, ev, av, reason))
    return diffs


def compare_results(contract: JobContract, scenario_index: int, exp: JobResult, act: JobResult) -> list[JobDiff]:
    diffs: list[JobDiff] = []
    if act.timed_out:
        diffs.append(JobDiff(scenario_index, "JOB", None, "TIMEOUT", False, True, "candidate timed out"))
        return diffs
    if exp.abended != act.abended or exp.abend_code != act.abend_code:
        diffs.append(
            JobDiff(scenario_index, "JOB", None, "ABEND", exp.abend_code, act.abend_code, "abend outcome differs")
        )
    if not act.abended and act.return_code != exp.return_code:
        diffs.append(
            JobDiff(scenario_index, "JOB", None, "RETURN-CODE", exp.return_code, act.return_code, "return code differs")
        )
    for ds in contract.datasets:
        if not ds.is_result:
            continue
        if ds.dd_name in act.malformed:
            diffs.append(
                JobDiff(
                    scenario_index, ds.dd_name, None, "FILE-LENGTH",
                    f"records of {ds.record_length} bytes", f"{act.malformed[ds.dd_name]} bytes in total",
                    "not a whole number of records",
                )
            )
            continue
        e_recs = exp.outputs.get(ds.dd_name, [])
        a_recs = act.outputs.get(ds.dd_name, [])
        if len(e_recs) != len(a_recs):
            diffs.append(
                JobDiff(scenario_index, ds.dd_name, None, "RECORD-COUNT", len(e_recs), len(a_recs), "record count differs")
            )
        for i, (e, a) in enumerate(zip(e_recs, a_recs)):
            diffs.extend(compare_records(contract, ds, scenario_index, i, e, a))
    return diffs


# --------------------------------------------------------------------------- #
# Engine and report
# --------------------------------------------------------------------------- #


@dataclass
class JobReport:
    contract_name: str
    scenarios: int
    matched: int
    legacy_abends: int
    diffs: list[JobDiff]
    records_compared: int

    @property
    def mismatched(self) -> int:
        return self.scenarios - self.matched

    @property
    def passed(self) -> bool:
        return self.mismatched == 0

    def clusters(self) -> list[tuple[tuple[str, str, str], int, JobDiff]]:
        groups: dict[tuple[str, str, str], list[JobDiff]] = {}
        for d in self.diffs:
            groups.setdefault(d.cluster_key, []).append(d)
        scen_counts = {k: len({d.scenario_index for d in v}) for k, v in groups.items()}
        return sorted(
            ((k, scen_counts[k], v[0]) for k, v in groups.items()), key=lambda t: (-t[1], t[0])
        )

    def format_markdown(self) -> str:
        lines = [
            f"# Job verification: {self.contract_name}",
            "",
            f"- Scenarios: **{self.scenarios}** (legacy abended in {self.legacy_abends})",
            f"- Output records compared: **{self.records_compared}**",
            f"- Matching scenarios: **{self.matched}** / {self.scenarios}",
            f"- Verdict: **{'EQUIVALENT on all scenarios' if self.passed else 'DIFFERENCES FOUND'}**",
        ]
        if self.diffs:
            lines += [
                "",
                "## Discrepancy clusters",
                "",
                "| Dataset | Field | Kind | Scenarios | First example (scenario / record: expected -> actual) |",
                "|---|---|---|---|---|",
            ]
            for (dataset, fname, kind), count, ex in self.clusters():
                example = (
                    f"#{ex.scenario_index} / {ex.record_index}: "
                    f"`{_show(ex.expected)}` -> `{_show(ex.actual)}`"
                )
                lines.append(f"| {dataset} | {fname} | {kind} | {count} | {example} |")
        return "\n".join(lines) + "\n"


def _show(value: Any, limit: int = 40) -> str:
    """Render a value for a report: escape non-printables, collapse long padding runs."""
    if not isinstance(value, str):
        return str(value)
    text = re.sub(
        r"([\x00-\x1f ])\1{4,}",
        lambda m: f"{_esc(m.group(1))}×{len(m.group(0))}",
        value,
    )
    text = "".join(ch if ch.isprintable() else _esc(ch) for ch in text)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _esc(ch: str) -> str:
    if ch == " ":
        return "␠"
    return ch if ch.isprintable() else f"\\x{ord(ch):02x}"


class JobEngine:
    def __init__(self, contract: JobContract, legacy: CobolJobRunner, candidate: JavaJobRunner) -> None:
        self.contract = contract
        self.legacy = legacy
        self.candidate = candidate

    def verify(self, scenarios: list[Scenario]) -> JobReport:
        all_diffs: list[JobDiff] = []
        matched = 0
        legacy_abends = 0
        records = 0
        for idx, scenario in enumerate(scenarios):
            exp = self.legacy.run(scenario)
            if exp.timed_out:
                raise RunnerError(f"Legacy program timed out on scenario {idx}")
            if exp.abended:
                legacy_abends += 1
            act = self.candidate.run(scenario)
            records += sum(len(v) for v in exp.outputs.values())
            diffs = compare_results(self.contract, idx, exp, act)
            if not diffs:
                matched += 1
            all_diffs.extend(diffs)
        return JobReport(
            contract_name=self.contract.name,
            scenarios=len(scenarios),
            matched=matched,
            legacy_abends=legacy_abends,
            diffs=all_diffs,
            records_compared=records,
        )


def decode_dataset(contract: JobContract, dd_name: str, recs: list[bytes]) -> list[dict[str, Any]]:
    ds = contract.dataset(dd_name)
    return [decode_native_record(ds.record, r, sign_encoding=contract.sign_encoding) for r in recs]
