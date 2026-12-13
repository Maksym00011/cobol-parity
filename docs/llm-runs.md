# LLM translation runs

## CBACT04C: blind translation (2026-12-12)

**Setup.** The model was given a folder with only the following:

- the unmodified `CBACT04C.cbl`;
- its 5 copybooks;
- the job contract, with no `coverage` or `generator` sections and no comments;
- [PROTOCOL.md](blind/cbact04c/PROTOCOL.md), which describes how datasets, PARM, clock and abends are handed to a Java program.

It did not see the existing Java translations, the results, or this README. It could compile Java and test on its own data. It could not run the COBOL program.

- Model: Claude Opus 5.5, run as a fresh sub-agent with no conversation context. Not the API client in `llm/client.py`, because no `ANTHROPIC_API_KEY` was available.
- Isolation was enforced by instruction, not by a sandbox.
- The repair round was done by hand: the verifier's discrepancy report was pasted back unchanged. `SelfHealingTranslator` was not used.

**Scenarios.** Same as the other CBACT04C results: CardDemo sample data, 500 scenarios from the hand-written generator (seed 1) and 300 from the contract-driven generator (seed 1). That is 801 scenarios, 8,150 output records, 212 legacy abends.

| Round | Input to the model | Matching scenarios | Discrepancies |
|---|---|---|---|
| 1 | COBOL, copybooks, contract, protocol | **114 / 801** | `TRANSACT` `TRAN-DESC` tail and `FILLER@330`: spaces where the original writes binary zeros (687 scenarios) |
| 2 | + the verifier's report (2 clusters, one example each) | **801 / 801** | none |
| check | 300 new scenarios (contract-driven generator, seed 99), not seen in either round | **300 / 300** | none; these cover 60/62 reachable outcomes |

The only change between rounds was initialising the record buffers to binary zeros instead of spaces (5 lines).

**What the model got right blind.** It noticed all of these from the source alone:

- the last account is never updated (dead `ELSE` after `PERFORM UNTIL`);
- the account is rewritten before the next lookup, so it is already saved when a later lookup abends;
- interest is truncated, not rounded;
- high-order truncation keeps the sign, so `-0` can occur;
- the disclosure-group fallback to `DEFAULT` keeps the previous rate record;
- the abend U999 paths.

**What it got wrong.** It assumed uninitialised `WORKING-STORAGE` starts as spaces. It flagged this itself as an assumption in its first reply. The verifier showed it was wrong, with one example, and that was enough to fix it.

**What this shows and what it does not.**

- It shows that a strong model, given only the source, can produce a byte-exact translation of a real CardDemo batch job. It also shows that the differential report is enough to close the remaining gap without showing the model the right answer.
- It is one program and one model run. The model is the same family that built this tool, so it is not an independent benchmark.
- On z/OS the uninitialised bytes depend on compiler options, so "binary zeros" is correct for the GnuCOBOL oracle, not necessarily for the mainframe.

Reproduce the check:

```bash
.venv/bin/python examples/carddemo/cbact04c/run_cbact04c.py --candidate examples/carddemo/cbact04c/java/Cbact04cBlind.java --count 500
```

## CBTRN02C: blind translation (2026-12-13)

This used the same setup as for CBACT04C:
- a **new** sub-agent with no context, so it had not seen the CBACT04C lesson;
- only the COBOL, the copybooks, the contract without the coverage/generator sections, and [PROTOCOL.md](blind/cbtrn02c/PROTOCOL.md).

The scenarios were CardDemo's sample data plus 500 from the contract-driven generator (seed 1): 501 scenarios, 13,739 output records and 56 legacy abends.

| Round | Input to the model | Matching scenarios | Discrepancies |
|---|---|---|---|
| 1 | COBOL, copybooks, contract, protocol | **220 / 501** | `TRANFILE` `FILLER@330` (281 scenarios) and `TCATBALF` `FILLER@28` of newly created balance records (29 scenarios): spaces where the original has binary zeros |
| 2 | + the verifier's report (2 clusters, one example each) | **501 / 501** | none |
| check | 300 new scenarios (seed 99), which cover 67/67 reachable outcomes | **300 / 300** | none |

The fix changed the starting value of the FILLER areas to binary zeros: 5 diff lines.

**What the model got right blind.** It found all of these from the source alone:
- the duplicate-transaction-id abend that leaves balances already updated;
- 103 overwriting 102;
- record buffers that keep the previous record after a failed READ;
- `INITIALIZE` skipping FILLER;
- high-order truncation on every `ADD`;
- byte-for-byte `MOVE`s;
- return code 4.

**Same blind spot as the CBACT04C run.** It again assumed that storage without a `VALUE` clause starts as spaces. It again fixed this from the report alone.

The limits listed for the CBACT04C run apply unchanged:
- same model family as the tool's author;
- isolation enforced by instruction, not a sandbox;
- repair round done by hand.

## Gotcha suite: live API run

[`tests/test_llm_live.py`](../tests/test_llm_live.py) (`@pytest.mark.live`) runs `SelfHealingTranslator` with `AnthropicClient` (default `claude-sonnet-5-5`, override with `COBOL_PARITY_LIVE_MODEL`) on the 6 gotcha programs. **Not run yet:** it needs `ANTHROPIC_API_KEY`.

```bash
export ANTHROPIC_API_KEY="..."
.venv/bin/pytest -m live -s tests/test_llm_live.py
```
