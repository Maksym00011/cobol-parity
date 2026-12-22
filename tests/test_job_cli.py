"""`cobol-parity job` on the tutorial program from docs/verify-your-program.md."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from cobol_parity.cli import main

TUTORIAL = Path(__file__).resolve().parents[1] / "examples" / "tutorial"


def job(action: str, *args: object, contract: Path = TUTORIAL / "contract.yaml") -> int:
    return main(["job", action, "--contract", str(contract), *map(str, args)])


@pytest.fixture()
def copy(tmp_path: Path) -> Path:
    return Path(shutil.copytree(TUTORIAL, tmp_path / "tutorial"))


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_check_runs_own_data(capsys: pytest.CaptureFixture[str]) -> None:
    assert job("check", "--count", 1, "--data", TUTORIAL / "data") == 0
    assert "| 0 | ORDERS 3, CUSTFILE 2 | RC 4 | INVOICES 2 |" in capsys.readouterr().out


def test_coverage_reaches_every_outcome(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    report = tmp_path / "out" / "coverage.md"
    assert job("coverage", "--report", report) == 0
    assert "**6 / 6**" in capsys.readouterr().out
    assert "**6 / 6**" in report.read_text(encoding="utf-8")


def test_first_attempt_has_the_three_findings_the_guide_describes(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    code = job(
        "verify", "--java", TUTORIAL / "java" / "ShipFeeFirst.java", "--data", TUTORIAL / "data",
        "--count", 20, "--save-failures", tmp_path / "fail",
    )
    out = capsys.readouterr().out
    assert code == 1
    assert "| INVOICES | INV-FEE | numeric delta |" in out
    assert "| INVOICES | FILE-LENGTH | not a whole number of records |" in out
    assert "| JOB | RETURN-CODE | return code differs |" in out

    case = tmp_path / "fail" / "scenario-0"
    fees = {k: [r["INV-FEE"] for r in json.loads((case / k / "INVOICES.json").read_text())] for k in ("expected", "actual")}
    assert fees == {"expected": ["41.62", "9.13"], "actual": ["41.63", "9.14"]}
    assert (case / "input" / "ORDERS.json").exists()


def test_fixed_version_is_equivalent() -> None:
    assert job(
        "verify", "--java", TUTORIAL / "java" / "ShipFee.java", "--data", TUTORIAL / "data", "--count", 60
    ) == 0


def test_wrong_dd_name_is_reported_at_once(copy: Path, capsys: pytest.CaptureFixture[str]) -> None:
    edit(copy / "contract.yaml", "dd_name: ORDERS", "dd_name: ORDERIN")
    edit(copy / "contract.yaml", "ORDERS.ORDER-CUST-ID", "ORDERIN.ORDER-CUST-ID")
    assert job("check", contract=copy / "contract.yaml") == 2
    err = capsys.readouterr().err
    assert "ORDERIN" in err and "Assigned but not in the contract: ORDERS" in err


@pytest.mark.parametrize(
    ("statement", "message"),
    [("EXEC SQL COMMIT END-EXEC", "EXEC SQL"), ("CALL 'RATECALC'", "CALL 'RATECALC'")],
)
def test_unsupported_features_are_named(
    copy: Path, capsys: pytest.CaptureFixture[str], statement: str, message: str
) -> None:
    edit(copy / "SHIPFEE.cbl", "CLOSE ORDER-FILE CUST-FILE INVOICE-FILE", statement)
    assert job("check", contract=copy / "contract.yaml") == 2
    assert message in capsys.readouterr().err


def test_data_that_does_not_fit_is_rejected_or_noted(copy: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # Text in a FILLER is not kept by the record codec: say so instead of dropping it silently.
    edit(copy / "data" / "ORDERS.txt", "ORD000010004200125  ", "ORD000010004200125XY")
    assert job("check", "--count", 0, "--data", copy / "data") == 0
    assert "ORDERS: 1 of 3 records are not reproduced byte for byte" in capsys.readouterr().out

    (copy / "data" / "CUSTFILE.txt").write_text("00007G01015" + " " * 20 + "\n", encoding="ascii")
    assert job("check", "--count", 0, "--data", copy / "data") == 2
    assert "the record length is 20" in capsys.readouterr().err

    (copy / "data" / "CUSTFILE.txt").unlink()
    assert job("check", "--count", 0, "--data", copy / "data") == 2
    assert "No data for CUSTFILE" in capsys.readouterr().err
