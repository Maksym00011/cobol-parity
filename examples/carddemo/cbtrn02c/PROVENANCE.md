# Provenance

| File | Source | Changes |
|---|---|---|
| `CBTRN02C.cbl` | [aws-samples/aws-mainframe-modernization-carddemo](https://github.com/aws-samples/aws-mainframe-modernization-carddemo) `app/cbl/CBTRN02C.cbl` at commit `59cc6c2fd7ebd7ef7925cad552a01a4b8b6e4d5e` | **None.** sha256 `708f3cadc555acab63f11e2f3238f5372ac7180e6b01197bf960d96bf0d2e83f`, checked by `tests/test_jobs_cbtrn02c.py`. |
| `../cpy/CVTRA06Y.cpy` (new), `../cpy/CVTRA05Y.cpy`, `../cpy/CVACT03Y.cpy`, `../cpy/CVACT01Y.cpy`, `../cpy/CVTRA01Y.cpy` | same repository, `app/cpy/` | None. The four shared copybooks are byte-identical to the ones used by CBACT04C. |
| `data/dailytran.txt` | same repository, `app/data/ASCII/` | None |
| `data/acctdata.txt`, `data/cardxref.txt`, `data/tcatbal.txt` | same repository, `app/data/ASCII/` (copies of the files under `../cbact04c/data/`) | None |
| `DALYREJS.cpy` | written for cobol-parity | Layout of the reject record. The program builds it inline as `DALYTRAN-RECORD` followed by an 80-byte validation trailer. |
| `contract.yaml`, `cbtrn02c_data.py` | written for cobol-parity | — |
| `java/Cbtrn02cBlind.java` | written blind by a fresh Claude sub-agent from the COBOL, copybooks and contract only (`docs/llm-runs.md`) | — |

CardDemo is licensed under the Apache License 2.0 (`../LICENSE`).

## How the program runs off the mainframe

The program runs the same way as `CBACT04C`, through the generic job runner:

- a driver program;
- a `CEE3ABD` stand-in;
- loaders and unloaders for the indexed files.

The step has no PARM. Two kinds of file appear here that `CBACT04C` does not have:

- an indexed file opened `OUTPUT` and written with random-access `WRITE` (`TRANFILE`);
- an indexed `I-O` file that gets new records as well as rewrites (`TCATBALF`).

No change to the runner was needed for either.

## Behaviour worth knowing before migrating this job

- **A duplicate transaction id posts money without a transaction record.** The program does three things for each transaction, in this order:
  1. updates the category balance;
  2. rewrites the account;
  3. writes the transaction.

  If the id already exists, the `WRITE` fails with status 22 and the job abends. By then the balance and the account already include the amount. The test `test_duplicate_transaction_id_posts_money_without_a_transaction` shows this.
- **Only the last validation failure is recorded.** A transaction that is both over the limit (102) and after the account's expiry date (103) is rejected with reason 103 only.
- **The credit-limit check does not use the account's current balance.** It uses `cycle credit − cycle debit + amount`.
- **The expiry check compares text.** `ACCT-EXPIRAION-DATE` is compared with the first 10 characters of the transaction timestamp as strings.
- **Reason code 109 can never be produced.** It means "account record not found on REWRITE", but the record was just read by the same key.
