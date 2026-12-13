"""CardDemo's own sample data as a CBTRN02C scenario."""

from __future__ import annotations

from pathlib import Path

from cobol_parity.codec import decode_native_record
from cobol_parity.jobs import JobContract, Scenario

HERE = Path(__file__).resolve().parent

_SAMPLE_FILES = {
    "DALYTRAN": "dailytran.txt",
    "XREFFILE": "cardxref.txt",
    "ACCTFILE": "acctdata.txt",
    "TCATBALF": "tcatbal.txt",
}


def sample_scenario(contract: JobContract) -> Scenario:
    scenario: Scenario = {}
    for dd, fname in _SAMPLE_FILES.items():
        ds = contract.dataset(dd)
        rows = []
        for line in (HERE / "data" / fname).read_text(encoding="ascii").splitlines():
            if line.strip():
                raw = line.rstrip("\r").ljust(ds.record_length).encode("ascii")
                rows.append(decode_native_record(ds.record, raw, sign_encoding=contract.sign_encoding))
        scenario[dd] = rows
    return scenario
