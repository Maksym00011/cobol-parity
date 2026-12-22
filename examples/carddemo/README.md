# AWS CardDemo Examples

This directory contains authentic copybooks (in `cpy/`) from [aws-samples/aws-mainframe-modernization-carddemo](https://github.com/aws-samples/aws-mainframe-modernization-carddemo) (Apache License 2.0, see `LICENSE` and `NOTICE`) and two standalone `FILE_IO` batch COBOL programs **written for this repository** (they are not CardDemo programs and do not reproduce CardDemo's logic):

For the real, unmodified CardDemo programs see [`cbact04c/`](cbact04c/) (interest calculation) and [`cbtrn02c/`](cbtrn02c/) (daily transaction posting). Measure decision coverage for either with `cobol-parity job coverage --contract examples/carddemo/<case>/contract.yaml`.

1. **`acct_extract/` (`CARDACCT.cbl`)** — reads authentic 300-byte `ACCOUNT-RECORD` (`CVACT01Y.cpy`) records via `DD_ACCTIN` and computes available credit, utilization %, and over-limit flags to `DD_ACCTOUT`.
2. **`int_calc/` (`CARDINT.cbl`)** — a simplified interest calculation inspired by CardDemo `CBACT04C.cbl` (unlike the real program it skips non-positive balances) (`COMPUTE WS-MONTHLY-INT = (TRAN-CAT-BAL * DIS-INT-RATE) / 1200` without `ROUNDED`) in `FILE_IO` sequential mode (`DD_INTIN` -> `DD_INTOUT`).

Run the 100,000-input verification demo:

```bash
.venv/bin/python examples/carddemo/run_demo.py --count 100000 --out-dir /tmp/carddemo_cert
```
