# cobol-parity

Differential verification engine for **COBOL → Java** migrations.

Instead of trusting that translated code "looks right", `cobol-parity` runs both the legacy COBOL program and the candidate Java implementation on identical inputs in isolation, compares outputs field by field according to a formal module contract, shrinks failing counterexamples, measures COBOL coverage and Java mutation scores, and produces an auditable module verification certificate.

## Implemented Capabilities (Stages 1–6)

1. **Contract & Copybook Engine:** parses `DISPLAY`, `COMP-3`/`PACKED-DECIMAL`, `COMP`/`BINARY`, `FILLER`, `REDEFINES`, `OCCURS`, `SIGN LEADING/TRAILING SEPARATE`, and generates exact fixed-width and native binary codecs.
2. **Dual Execution Modes (`SUBPROGRAM` + `FILE_IO`):** runs both `CALL`-based subprograms and standalone sequential batch programs via `DD_*` bindings (`GnuCOBOL` + `Java` single-process batching).
3. **Gotcha Catalog, Generator & Shrinking:** 7 documented COBOL semantic traps (truncation vs `ROUNDED`, silent high-order overflow, unsigned sign stripping, intermediate `COMPUTE` precision, EBCDIC collation, `COMP-3` boundaries, `REDEFINES`/group moves), boundary+random generator, batched delta-minimizer, and discrepancy clustering.
4. **Proof of Test Strength & Auditability:** `cobc --coverage` + `gcov` COBOL branch coverage, `BigDecimalMutator` + PIT (`pitest`) Java mutation integration, approved discrepancy waivers, and SHA-256 module certificates.
5. **Self-Healing LLM Loop & Independent Auditor Mode:** iterative repair fed with minimal counterexamples (`OpenAICompatibleClient` including local Ollama/vLLM, `AnthropicClient`, and offline `MockLLMClient`) plus standalone `cobol-parity audit` for third-party translations.
6. **AWS CardDemo Integration:** authentic CardDemo copybooks (`CVACT01Y.cpy`, `CVTRA02Y.cpy`, `CVTRA05Y.cpy`) and `FILE_IO` batch programs verified at 100,000-input scale.

## Quickstart

Requires **Python 3.12+**, **GnuCOBOL (`cobc`)**, and **JDK 21**.

```bash
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -v
```

### CLI Commands

```bash
# 1. Verify on explicit inputs
.venv/bin/cobol-parity run \
  --contract examples/fee_calc/contract.yaml \
  --cobol examples/fee_calc/fee_calc.cbl \
  --java examples/fee_calc/FeeCalcGood.java \
  --inputs examples/fee_calc/sample_inputs.json

# 2. Independent audit (generated inputs + COBOL coverage + Java mutation + certificate)
.venv/bin/cobol-parity audit \
  --contract examples/fee_calc/contract.yaml \
  --cobol examples/fee_calc/fee_calc.cbl \
  --java examples/fee_calc/FeeCalcGood.java \
  --count 200 --coverage --mutation

# 3. Full 100,000-input AWS CardDemo verification demo
.venv/bin/python examples/carddemo/run_demo.py --count 100000 --out-dir /tmp/carddemo_cert
```
