# Job verification: carddemo_cbact04c_interest

- Scenarios: **501** (legacy abended in 87)
- Output records compared: **5070**
- Matching scenarios: **0** / 501
- Verdict: **DIFFERENCES FOUND**

## Discrepancy clusters

| Dataset | Field | Kind | Scenarios | First example (scenario / record: expected -> actual) |
|---|---|---|---|---|
| ACCTFILE | ACCT-CURR-BAL | numeric delta | 451 | #1 / 0: `18602.17` -> `18602.18` |
| ACCTFILE | ACCT-CURR-CYC-DEBIT | numeric delta | 406 | #1 / 4: `235.36` -> `0.00` |
| ACCTFILE | ACCT-CURR-CYC-CREDIT | numeric delta | 399 | #1 / 4: `4569.68` -> `0.00` |
| TRANSACT | FILLER@330 | non-printable bytes differ | 316 | #0 / 0: `\x00×20` -> `␠×20` |
| TRANSACT | TRAN-DESC | non-printable bytes differ | 316 | #0 / 0: `Int. for a/c 00000000001\x00×76` -> `Int. for a/c 00000000001␠×76` |
| TRANSACT | TRAN-AMT | numeric delta | 282 | #1 / 0: `13931.03` -> `13931.04` |
| JOB | RETURN-CODE | return code differs | 182 | #4 / None: `16` -> `1` |
| TRANSACT | RECORD-COUNT | record count differs | 159 | #4 / None: `4` -> `0` |
| JOB | ABEND | abend outcome differs | 87 | #4 / None: `999` -> `None` |

Candidate: `Cbact04cIdiomatic.java` · seed 1 · 77s
