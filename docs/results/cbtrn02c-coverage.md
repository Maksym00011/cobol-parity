# Legacy coverage: CBTRN02C

Generated 58 scenarios (seed 1) in 14 s; kept a corpus of 7 that covers 67/67 reachable outcomes.

Progress (scenarios → outcomes covered): 1→44, 3→56, 4→60, 6→63, 8→64, 25→66, 58→67

- Scenarios: **7**
- Decision outcomes covered: **67 / 67** (100.0%)
- Excluded with a stated reason: 37
- Procedure lines executed: 247 / 339 (72.9%)

## Excluded

| Where | Decision | Outcome | Reason |
|---|---|---|---|
| line 203 ((main)) | `IF  END-OF-FILE = 'N'` | false (no ELSE) | Dead branch: PERFORM UNTIL END-OF-FILE = 'Y' already guarantees END-OF-FILE = 'N' here (the source is pinned by hash, so the line is stable). |
| line 239 (0000-DALYTRAN-OPEN) | `IF  DALYTRAN-STATUS = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 244 (0000-DALYTRAN-OPEN) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 257 (0100-TRANFILE-OPEN) | `IF  TRANFILE-STATUS = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 262 (0100-TRANFILE-OPEN) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 276 (0200-XREFFILE-OPEN) | `IF  XREFFILE-STATUS = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 281 (0200-XREFFILE-OPEN) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 294 (0300-DALYREJS-OPEN) | `IF  DALYREJS-STATUS = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 299 (0300-DALYREJS-OPEN) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 312 (0400-ACCTFILE-OPEN) | `IF  ACCTFILE-STATUS = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 317 (0400-ACCTFILE-OPEN) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 330 (0500-TCATBALF-OPEN) | `IF  TCATBALF-STATUS = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 335 (0500-TCATBALF-OPEN) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 351 (1000-DALYTRAN-GET-NEXT) | `IF  DALYTRAN-STATUS = '10'` | false (ELSE) | sequential READ status other than 00/10; needs an I/O error |
| line 360 (1000-DALYTRAN-GET-NEXT) | `IF  APPL-EOF` | false (ELSE) | follows from the previous I/O-error-only outcome |
| line 452 (2500-WRITE-REJECT-REC) | `IF DALYREJS-STATUS = '00'` | false (ELSE) | sequential WRITE failure; needs an I/O error |
| line 457 (2500-WRITE-REJECT-REC) | `IF  APPL-AOK` | false (ELSE) | sequential WRITE failure; needs an I/O error |
| line 481 (2700-UPDATE-TCATBAL) | `IF  TCATBALF-STATUS = '00'  OR '23'` | false (ELSE) | READ status other than 00/23; needs an I/O error |
| line 486 (2700-UPDATE-TCATBAL) | `IF  APPL-AOK` | false (ELSE) | follows from the previous I/O-error-only outcome |
| line 512 (2700-A-CREATE-TCATBAL-REC) | `IF  TCATBALF-STATUS = '00'` | false (ELSE) | WRITE/REWRITE of a balance record the program has just found missing (WRITE) or just read or written (REWRITE); fails only on an I/O error |
| line 517 (2700-A-CREATE-TCATBAL-REC) | `IF  APPL-AOK` | false (ELSE) | WRITE/REWRITE of a balance record the program has just found missing (WRITE) or just read or written (REWRITE); fails only on an I/O error |
| line 530 (2700-B-UPDATE-TCATBAL-REC) | `IF  TCATBALF-STATUS = '00'` | false (ELSE) | WRITE/REWRITE of a balance record the program has just found missing (WRITE) or just read or written (REWRITE); fails only on an I/O error |
| line 535 (2700-B-UPDATE-TCATBAL-REC) | `IF  APPL-AOK` | false (ELSE) | WRITE/REWRITE of a balance record the program has just found missing (WRITE) or just read or written (REWRITE); fails only on an I/O error |
| line 554 (2800-UPDATE-ACCOUNT-REC) | `REWRITE FD-ACCTFILE-REC FROM  ACCOUNT-RECORD` | INVALID KEY | REWRITE of the account record read by the same key in 1500-B-LOOKUP-ACCT; it cannot be missing. Reason code 109 is unreachable. |
| line 585 (9000-DALYTRAN-CLOSE) | `IF  DALYTRAN-STATUS = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 590 (9000-DALYTRAN-CLOSE) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 603 (9100-TRANFILE-CLOSE) | `IF  TRANFILE-STATUS = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 608 (9100-TRANFILE-CLOSE) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 622 (9200-XREFFILE-CLOSE) | `IF  XREFFILE-STATUS = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 627 (9200-XREFFILE-CLOSE) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 640 (9300-DALYREJS-CLOSE) | `IF  DALYREJS-STATUS = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 645 (9300-DALYREJS-CLOSE) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 658 (9400-ACCTFILE-CLOSE) | `IF  ACCTFILE-STATUS  = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 663 (9400-ACCTFILE-CLOSE) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 677 (9500-TCATBALF-CLOSE) | `IF  TCATBALF-STATUS  = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 682 (9500-TCATBALF-CLOSE) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 715 (9910-DISPLAY-IO-STATUS) | `IF  IO-STATUS NOT NUMERIC` | true | non-numeric or 9x file status; only on implementation-level I/O errors |
