# cobol-parity

[![CI](https://github.com/Maksym00011/cobol-parity/actions/workflows/ci.yml/badge.svg)](https://github.com/Maksym00011/cobol-parity/actions/workflows/ci.yml)

Differential verification engine for **COBOL → Java** migrations.

Instead of trusting that translated code "looks right", `cobol-parity` runs the legacy COBOL program and the candidate Java implementation on identical inputs in isolation and compares every output, byte by byte and field by field, against a formal contract. Differences are clustered, shrunk to small counterexamples and reported.

It is an independent verifier: it does not care who or what produced the Java, whether a person, a commercial translator or an LLM.

## Try it

With Docker, nothing else to install. The first build compiles GnuCOBOL, so it takes several minutes:

```bash
docker build -t cobol-parity https://github.com/Maksym00011/cobol-parity.git
```

```bash
docker run --rm cobol-parity job verify --contract /examples/carddemo/cbact04c/contract.yaml --java /examples/carddemo/cbact04c/java/Cbact04cIdiomatic.java --count 50
```

This compares AWS's interest-calculation job with a clean-looking Java rewrite and reports where they differ.

**To check your own program, follow [Verify your own program](docs/verify-your-program.md).** You write one YAML contract; no Python is needed.

## At a glance

Two batch jobs from AWS's open-source mainframe sample application [CardDemo](https://github.com/aws-samples/aws-mainframe-modernization-carddemo) run here **unmodified**. Their hashes are checked by the tests. Each job has its own contract; nothing else is program-specific.

| | [`CBACT04C`](examples/carddemo/cbact04c/) interest calculation | [`CBTRN02C`](examples/carddemo/cbtrn02c/) transaction posting |
|---|---|---|
| Reachable decision outcomes covered by generated scenarios | **62 / 62** | **67 / 67** |
| "Clean" hand-written Java translation | **0 / 501** scenarios match | — |
| **Blind LLM translation**: first attempt → after one round of feeding back the diff report | **114 / 801 → 801 / 801** | **220 / 501 → 501 / 501** |
| Blind translation on scenarios it never saw | 300 / 300 | 300 / 300 |
| Legacy behaviour a migration would silently change | the last account is never updated; uninitialised bytes in every transaction record | a duplicate transaction id posts the money but writes no transaction record |

In the blind runs the model saw only the COBOL source, the copybooks and the contract. It never saw the answer: only the tool's discrepancy report. The setup and its limits are in [docs/llm-runs.md](docs/llm-runs.md).

## Real-world check: AWS CardDemo `CBACT04C`, unmodified

[`CBACT04C`](examples/carddemo/cbact04c/) is the monthly interest batch job from AWS's open-source mainframe sample application. It runs here **byte-for-byte as published** (its hash is checked by the tests). It reads four VSAM-style indexed files (one with an alternate key), rewrites the account file in place, writes a transaction file, takes a JCL `PARM` and abends through `CEE3ABD`. See [PROVENANCE.md](examples/carddemo/cbact04c/PROVENANCE.md).

Two Java translations were checked on CardDemo's sample data plus 500 generated scenarios (5,070 output records, 87 scenarios on abend paths):

| Translation | Matching scenarios | What the tool found |
|---|---|---|
| [`Cbact04cIdiomatic.java`](examples/carddemo/cbact04c/java/Cbact04cIdiomatic.java): clean modern style | **0 / 501** | 1-cent rounding differences (`HALF_UP` vs truncation); it updates the last account, which the original never does; crashes on values the original silently truncates; exceptions instead of abend U999, losing already-written transactions; spaces where the original writes uninitialised storage |
| [`Cbact04c.java`](examples/carddemo/cbact04c/java/Cbact04c.java): behaviour-preserving | **501 / 501** | Its first version also missed the uninitialised-storage bytes; fixed after the run |
| [`Cbact04cBlind.java`](examples/carddemo/cbact04c/java/Cbact04cBlind.java): **blind LLM translation**, model saw only the COBOL, copybooks and contract | **114 / 801 → 801 / 801** after one repair round | Correct on its first attempt on arithmetic, abends, return codes and the never-updated last account. It wrote spaces where the original writes uninitialised storage; fixed from the diff report alone. See [docs/llm-runs.md](docs/llm-runs.md) |

Full reports: [docs/results/](docs/results/). Reproduce:

```bash
.venv/bin/python examples/carddemo/cbact04c/run_cbact04c.py --candidate idiomatic --count 500
```

### How much of the program the scenarios exercise

A green run only means something if the inputs drive the legacy program down every path. `cobol-parity` lists every decision outcome in the COBOL source: each `IF` true/false, each `EVALUATE WHEN`, and each `INVALID KEY` / `AT END` / `SIZE ERROR` branch. It then counts how often each one ran, using GnuCOBOL statement tracing.

For CBACT04C that is 92 outcomes:

- **30 are excluded, each with a reason in [`contract.yaml`](examples/carddemo/cbact04c/contract.yaml).**
  - 29 handle `OPEN`/`READ`/`WRITE`/`CLOSE` failures, which input data cannot cause (they need I/O fault injection).
  - 1 is the dead `ELSE` described below.
- **All 62 reachable outcomes are covered.**

The [generic scenario generator](src/cobol_parity/scenario_gen.py) gets there from the contract alone, with no program-specific code:

1. **Shared value pools.** The contract declares which fields share values across files, e.g. the account id in the account, cross-reference and balance files. The generator draws one small pool per scenario, so lookups between files hit.
2. **Gaps.** It then drops some records so that lookups also miss.
3. **Numeric values.** These are biased to PICTURE limits.
4. **Literals.** Literals from the program's own logic (`'DEFAULT'`) are mixed in.

With seed 1, coverage-guided generation reached all 62 outcomes after 345 scenarios. It kept a corpus of 5 scenarios that alone reproduces full coverage ([report](docs/results/cbact04c-coverage.md)). An exclusion that execution contradicts is reported as an error.

```bash
.venv/bin/cobol-parity job coverage --contract examples/carddemo/cbact04c/contract.yaml
```

Two behaviours worth knowing before migrating this job:

- **The last account in the file is never updated.** The `PERFORM UNTIL` loop exits before its `ELSE` branch runs, so the final account's interest is never added and its cycle totals are never reset. A "clean" rewrite silently fixes this. Whether the fix is wanted is a business decision, but it has to be made knowingly.
- **Part of every transaction record is uninitialised memory.** `TRAN-RECORD` has no `VALUE` clauses. Under GnuCOBOL `-std=ibm` the unwritten bytes are binary zeros; on z/OS they depend on compiler and runtime options.

## Second job: CardDemo `CBTRN02C`, unmodified

[`CBTRN02C`](examples/carddemo/cbtrn02c/) is the daily transaction posting job. It validates each transaction (card, account, credit limit, expiry), then either posts it or writes it to a reject file. Compared with CBACT04C, it adds two kinds of file: an indexed file written with random-access `WRITE`, and an `I-O` file that receives new records as well as rewrites. **No code in `cobol-parity` was changed for it**; only a [contract](examples/carddemo/cbtrn02c/contract.yaml) was written.

| | |
|---|---|
| Reachable decision outcomes covered by the generic generator | **67 / 67** after 58 scenarios (37 I/O-failure or dead outcomes excluded with reasons) ([report](docs/results/cbtrn02c-coverage.md)) |
| Blind LLM translation ([`Cbtrn02cBlind.java`](examples/carddemo/cbtrn02c/java/Cbtrn02cBlind.java)) | **220 / 501 → 501 / 501** after one repair round; **300 / 300** on unseen scenarios |

On its first attempt the model wrote spaces into two FILLER areas that the original leaves as binary zeros. The diff report alone was enough for it to fix this.

While writing the contract, the coverage check flagged one of the exclusions as wrong: it covered an outcome that execution actually takes, and was narrowed.

Worth knowing before migrating this job:

- **A duplicate transaction id posts money with no transaction record.** The program updates the category balance and rewrites the account *before* it writes the transaction. If the id already exists, that write fails and the job abends, but both balances already include the amount. A test demonstrates this.
- **Only the last validation failure is kept.** Expiry (103) overwrites over-limit (102).
- **The credit-limit check ignores the current balance.** It uses cycle credit − cycle debit + amount.

See [PROVENANCE.md](examples/carddemo/cbtrn02c/PROVENANCE.md) for the full list.

## What exists, and how far it goes

| Area | Status |
|---|---|
| Copybook parser and codecs (`DISPLAY`, `COMP-3`, `COMP`, `REDEFINES`, `OCCURS`, separate signs, EBCDIC overpunch) | Working, unit-tested |
| Subprogram mode (`CALL ... USING`) and single-file batch mode | Working on the example programs in `examples/` |
| **Batch-job mode** ([`jobs.py`](src/cobol_parity/jobs.py)): unmodified programs, several datasets, indexed files with alternate keys, I-O rewrite, JCL `PARM`, abends, frozen clock, per-run timeouts | Working on `CBACT04C` and `CBTRN02C` |
| Gotcha catalog: truncation vs `ROUNDED`, silent overflow, unsigned sign loss, intermediate precision, EBCDIC collation, `COMP-3` | 6 golden COBOL/Java pairs, each caught |
| Input generator, shrinker, discrepancy clustering | Working. The single-record generator is still tuned to the bundled examples |
| **Multi-dataset scenario generator** ([`scenario_gen.py`](src/cobol_parity/scenario_gen.py)): cross-file value domains from the contract, coverage-guided | Reaches every reachable outcome of `CBACT04C` and `CBTRN02C` with no program-specific code |
| COBOL line/branch coverage (`cobc --coverage` + `gcov`) | Working for subprogram/file modes |
| **Decision-outcome coverage for job mode** ([`cobol_structure.py`](src/cobol_parity/cobol_structure.py), [`job_coverage.py`](src/cobol_parity/job_coverage.py)): `IF`/`EVALUATE`/conditional phrases, exclusions with reasons | Working on `CBACT04C` and `CBTRN02C`. The decision extractor is a small tokenizer, not a full COBOL parser |
| Java mutation testing | Built-in BigDecimal mutator works; PIT integration only generates a Maven project and parses reports, it has not been run end to end |
| LLM repair loop | Two blind translations were repaired from the diff report: a sub-agent, with the round trip done by hand ([docs/llm-runs.md](docs/llm-runs.md)). `SelfHealingTranslator` with the Anthropic API has been tested with a mock client only |
| Waivers and SHA-256 certificates | Working |

The programs under `examples/carddemo/acct_extract` and `examples/carddemo/int_calc` are **not** CardDemo programs. They were written for this repository using CardDemo copybooks.

## Known limits

- Job mode runs one fixed-format batch program with fixed-length sequential or indexed files. `EXEC SQL` (DB2), `EXEC CICS`, called subprograms, variable-length records and relative files are not supported.
- The oracle is GnuCOBOL, not IBM Enterprise COBOL on z/OS. Arithmetic, collating and uninitialised-storage behaviour can differ; final sign-off needs a run on the target mainframe.
- GnuCOBOL freezes `FUNCTION CURRENT-DATE` only to the second, so timestamps are compared up to seconds.
- On an abend, GnuCOBOL closes and flushes open files. z/OS may leave buffered output unwritten.
- Job mode runs one scenario at a time (~150 ms per scenario with JVM start-up).
- Job-mode coverage uses `-ftraceall`, not `gcov`. After an abend, `gcov` attributed the runtime's implicit `CLOSE` to COBOL lines that never ran, which made coverage look higher than it was.
- I/O error paths (failed `OPEN`, `WRITE`, `CLOSE`) are excluded from coverage, not tested. Testing them needs fault injection, which is not built yet.

## Quickstart

Requires **Python 3.12+**, **GnuCOBOL 3.2 (`cobc`)** built with an indexed-file handler, and **JDK 21**.

```bash
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

### CLI

```bash
# Verify an unmodified batch job (see docs/verify-your-program.md)
.venv/bin/cobol-parity job verify \
  --contract examples/tutorial/contract.yaml \
  --java examples/tutorial/java/ShipFee.java

# Verify on explicit inputs
.venv/bin/cobol-parity run \
  --contract examples/fee_calc/contract.yaml \
  --cobol examples/fee_calc/fee_calc.cbl \
  --java examples/fee_calc/FeeCalcGood.java \
  --inputs examples/fee_calc/sample_inputs.json

# Independent audit (generated inputs + COBOL coverage + Java mutation + certificate)
.venv/bin/cobol-parity audit \
  --contract examples/fee_calc/contract.yaml \
  --cobol examples/fee_calc/fee_calc.cbl \
  --java examples/fee_calc/FeeCalcGood.java \
  --count 200 --coverage --mutation
```

### Java translations in job mode

The candidate is one `.java` file with a `main` method:

- every dataset path is in `DD_<NAME>`; files are fixed-length records without separators, and indexed inputs are sorted by primary key;
- datasets with direction `io` are rewritten in place with their final content;
- `PARITY_PARM` holds the JCL PARM text and `PARITY_NOW` the frozen clock;
- an abend exits with status 16 after printing `PARITY-ABEND U<code>` to stderr.

The full protocol handed to the blind translators is in [docs/blind/](docs/blind/).

## License

Apache License 2.0; see [LICENSE](LICENSE) and [NOTICE](NOTICE). The COBOL programs, copybooks and sample data under `examples/carddemo/` come from AWS CardDemo, also Apache 2.0, and are used unmodified.
