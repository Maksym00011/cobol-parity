"""Scenario sources for CBACT04C.

* ``sample_scenario`` - the sample data AWS ships with CardDemo (all balances are 0).
* ``random_scenarios`` - seeded, referentially consistent datasets that push on the
  program's edges: missing disclosure groups (DEFAULT fallback), zero / negative /
  huge rates and balances, truncation, overflow, missing accounts or cards (abend).

This generator is specific to CBACT04C: a generic multi-dataset generator is
future work.
"""

from __future__ import annotations

import random
from decimal import Decimal
from pathlib import Path
from typing import Any

from cobol_parity.codec import decode_native_record
from cobol_parity.contract import FieldSpec, PicKind
from cobol_parity.jobs import JobContract, Scenario

HERE = Path(__file__).resolve().parent
_SAMPLE_FILES = {
    "TCATBALF": "tcatbal.txt",
    "XREFFILE": "cardxref.txt",
    "DISCGRP": "discgrp.txt",
    "ACCTFILE": "acctdata.txt",
}
TYPES = ["01", "02", "03"]
CATS = [1, 2, 3, 4]
GROUPS = ["A000000000", "GOLD", "PLATINUM", "ZEROAPR", ""]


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


def _filler(rng: random.Random, f: FieldSpec) -> Any:
    if f.kind == PicKind.ALPHANUMERIC:
        return "".join(rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 -") for _ in range(rng.randint(0, f.length)))
    digits = rng.randint(0, f.int_digits)
    value = Decimal(rng.randint(0, 10**digits - 1)) + Decimal(rng.randint(0, 10**f.frac_digits - 1)).scaleb(-f.frac_digits)
    if f.signed and rng.random() < 0.3:
        value = -value
    return value.quantize(Decimal(1).scaleb(-f.frac_digits)) if f.frac_digits else value


def _row(rng: random.Random, contract: JobContract, dd: str, **values: Any) -> dict[str, Any]:
    record = contract.dataset(dd).record
    row = {f.name: _filler(rng, f) for f in record.data_fields}
    row.update({k.replace("_", "-"): v for k, v in values.items()})
    return row


def _money(rng: random.Random, int_digits: int) -> Decimal:
    choice = rng.random()
    if choice < 0.15:
        v = Decimal(0)
    elif choice < 0.55:
        v = Decimal(rng.randint(1, 500_000)) / 100
    elif choice < 0.85:
        v = Decimal(rng.randint(1, 10**8)) / 100 + Decimal("0.01") * rng.choice([1, 3, 7, 9])
    else:  # near the top of the PICTURE: overflow territory
        v = Decimal(10**int_digits) - Decimal(rng.randint(1, 10**6)) / 100
    if rng.random() < 0.25:
        v = -v
    return v.quantize(Decimal("0.01"))


def _rate(rng: random.Random) -> Decimal:
    return rng.choice(
        [Decimal("0"), Decimal("0.01"), Decimal("15.00"), Decimal("25.00"), Decimal("24.99"),
         Decimal("99.99"), Decimal("-5.00"), Decimal("9999.99"),
         (Decimal(rng.randint(1, 4000)) / 100)]
    )


def random_scenario(contract: JobContract, seed: int) -> Scenario:
    rng = random.Random(seed)
    n_accounts = rng.randint(1, 6)
    acct_ids = rng.sample(range(1, 10**11), n_accounts)
    card_nums = rng.sample(range(10**15, 10**16), n_accounts)

    discgrp = []
    for group in GROUPS + ["DEFAULT"]:
        if group != "DEFAULT" and rng.random() < 0.2:
            continue  # a whole group without rates -> DEFAULT fallback
        for t in TYPES:
            for c in CATS:
                keep = rng.random() < (0.98 if group == "DEFAULT" else 0.7)
                if keep:
                    discgrp.append(_row(rng, contract, "DISCGRP", DIS_ACCT_GROUP_ID=group,
                                        DIS_TRAN_TYPE_CD=t, DIS_TRAN_CAT_CD=Decimal(c), DIS_INT_RATE=_rate(rng)))

    accounts, xrefs, tcatbal = [], [], []
    for acct, card in zip(acct_ids, card_nums):
        accounts.append(_row(rng, contract, "ACCTFILE", ACCT_ID=Decimal(acct), ACCT_GROUP_ID=rng.choice(GROUPS),
                             ACCT_CURR_BAL=_money(rng, 10), ACCT_CURR_CYC_CREDIT=_money(rng, 10),
                             ACCT_CURR_CYC_DEBIT=_money(rng, 10)))
        if rng.random() > 0.03:
            xrefs.append(_row(rng, contract, "XREFFILE", XREF_CARD_NUM=str(card), XREF_ACCT_ID=Decimal(acct)))
        combos = rng.sample([(t, c) for t in TYPES for c in CATS], rng.randint(1, 4))
        for t, c in combos:
            tcatbal.append(_row(rng, contract, "TCATBALF", TRANCAT_ACCT_ID=Decimal(acct), TRANCAT_TYPE_CD=t,
                                TRANCAT_CD=Decimal(c), TRAN_CAT_BAL=_money(rng, 9)))
    if rng.random() < 0.03:  # category balance for an account that does not exist
        ghost = rng.randrange(1, 10**11)
        if ghost not in acct_ids:
            tcatbal.append(_row(rng, contract, "TCATBALF", TRANCAT_ACCT_ID=Decimal(ghost), TRANCAT_TYPE_CD="01",
                                TRANCAT_CD=Decimal(1), TRAN_CAT_BAL=_money(rng, 9)))

    return {"TCATBALF": tcatbal, "XREFFILE": xrefs, "DISCGRP": discgrp, "ACCTFILE": accounts}


def random_scenarios(contract: JobContract, count: int, seed: int = 0) -> list[Scenario]:
    return [random_scenario(contract, seed * 1_000_003 + i) for i in range(count)]
