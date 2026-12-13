# Provenance

| File | Source | Changes |
|---|---|---|
| `CBACT04C.cbl` | [aws-samples/aws-mainframe-modernization-carddemo](https://github.com/aws-samples/aws-mainframe-modernization-carddemo) `app/cbl/CBACT04C.cbl` at commit `59cc6c2fd7ebd7ef7925cad552a01a4b8b6e4d5e` | **None.** sha256 `5084bb8b0c9a0f0199f737487ae1863f12e43cabbdc459a62b6b67bedc683cc4`, checked by `tests/test_jobs_cbact04c.py`. |
| `../cpy/CVTRA01Y.cpy`, `../cpy/CVACT03Y.cpy`, `../cpy/CVTRA02Y.cpy`, `../cpy/CVACT01Y.cpy`, `../cpy/CVTRA05Y.cpy` | same repository, `app/cpy/` | None |
| `data/*.txt` | same repository, `app/data/ASCII/` | None |
| `contract.yaml`, `scenarios.py`, `run_cbact04c.py` | written for cobol-parity | — |
| `java/Cbact04c.java`, `java/Cbact04cIdiomatic.java` | written for cobol-parity by Claude (an AI model) | — |
| `java/Cbact04cBlind.java` | written blind by a fresh Claude sub-agent from the COBOL, copybooks and contract only (`docs/llm-runs.md`) | — |

CardDemo is licensed under the Apache License 2.0 (`../LICENSE`).

## How the program runs off the mainframe

cobol-parity does not edit the program. It adds three things around it:

- a driver that passes the JCL `PARM` the way z/OS does (halfword length + text);
- a stand-in for the Language Environment routine `CEE3ABD` that ends the run with
  return code 16 and records the abend code;
- loaders and unloaders that turn flat files into GnuCOBOL indexed files (VSAM KSDS
  stand-ins, including the alternate key on `XREFFILE`) and back.

## About the Java translations

The first two translations were not produced blind, so they show what the tool catches,
not how well an LLM translates. `Cbact04cBlind.java` was: see `docs/llm-runs.md`.

- `Cbact04cIdiomatic.java` is written the way modernization code usually looks: grouped
  loop, `HALF_UP` rounding, exceptions. It reads as correct.
- `Cbact04c.java` aims to preserve behaviour. Its first version still missed one thing
  (it padded `TRAN-DESC` with spaces where the program writes uninitialised storage);
  the differential run found it and the file was fixed.
