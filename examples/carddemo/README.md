# AWS CardDemo Examples

This directory contains authentic copybooks (`CVACT01Y.cpy`, `CVTRA02Y.cpy`, `CVTRA05Y.cpy`) from [aws-samples/aws-mainframe-modernization-carddemo](https://github.com/aws-samples/aws-mainframe-modernization-carddemo) (Apache License 2.0, see `LICENSE`) and two standalone `FILE_IO` batch COBOL programs modeled on CardDemo batch jobs:

1. **`acct_extract/` (`CARDACCT.cbl`)** — reads authentic 300-byte `ACCOUNT-RECORD` (`CVACT01Y.cpy`) records via `DD_ACCTIN` and computes available credit, utilization %, and over-limit flags to `DD_ACCTOUT`.
2. **`int_calc/` (`CARDINT.cbl`)** — models CardDemo `CBACT04C.cbl` monthly interest calculation (`COMPUTE WS-MONTHLY-INT = (TRAN-CAT-BAL * DIS-INT-RATE) / 1200` without `ROUNDED`) in `FILE_IO` sequential mode (`DD_INTIN` -> `DD_INTOUT`).

Run the 100,000-input verification demo:

```bash
.venv/bin/python examples/carddemo/run_demo.py --count 100000 --out-dir /tmp/carddemo_cert
```
