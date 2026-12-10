# Legacy coverage: CBACT04C

Generated 345 scenarios (seed 1) in 38 s; kept a corpus of 5 that covers 62/62 reachable outcomes.

Progress (scenarios → outcomes covered): 1→49, 6→53, 7→57, 19→60, 345→62

- Scenarios: **5**
- Decision outcomes covered: **62 / 62** (100.0%)
- Excluded with a stated reason: 30
- Procedure lines executed: 218 / 294 (74.1%)

## Excluded

| Where | Decision | Outcome | Reason |
|---|---|---|---|
| line 189 ((main)) | `IF  END-OF-FILE = 'N'` | false (ELSE) | Dead code: PERFORM UNTIL tests END-OF-FILE before each pass, so this ELSE (the final account update) can never run. This is why the last account is never rewritten. |
| line 237 (0000-TCATBALF-OPEN) | `IF  TCATBALF-STATUS = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 242 (0000-TCATBALF-OPEN) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 255 (0100-XREFFILE-OPEN) | `IF  XREFFILE-STATUS = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 260 (0100-XREFFILE-OPEN) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 273 (0200-DISCGRP-OPEN) | `IF  DISCGRP-STATUS = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 278 (0200-DISCGRP-OPEN) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 292 (0300-ACCTFILE-OPEN) | `IF  ACCTFILE-STATUS = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 297 (0300-ACCTFILE-OPEN) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 310 (0400-TRANFILE-OPEN) | `IF  TRANFILE-STATUS = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 315 (0400-TRANFILE-OPEN) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 330 (1000-TCATBALF-GET-NEXT) | `IF  TCATBALF-STATUS  = '10'` | false (ELSE) | READ NEXT status other than 00/10; needs an I/O error |
| line 339 (1000-TCATBALF-GET-NEXT) | `IF  APPL-EOF` | false (ELSE) | follows from the previous I/O-error-only outcome |
| line 357 (1050-UPDATE-ACCOUNT) | `IF  ACCTFILE-STATUS  = '00'` | false (ELSE) | REWRITE/WRITE failure; needs an I/O error |
| line 362 (1050-UPDATE-ACCOUNT) | `IF  APPL-AOK` | false (ELSE) | REWRITE/WRITE failure; needs an I/O error |
| line 422 (1200-GET-INTEREST-RATE) | `IF  DISCGRP-STATUS  = '00'  OR '23'` | false (ELSE) | READ status other than 00/23; needs an I/O error |
| line 428 (1200-GET-INTEREST-RATE) | `IF  APPL-AOK` | false (ELSE) | follows from the previous I/O-error-only outcome |
| line 501 (1300-B-WRITE-TX) | `IF  TRANFILE-STATUS   = '00'` | false (ELSE) | REWRITE/WRITE failure; needs an I/O error |
| line 507 (1300-B-WRITE-TX) | `IF  APPL-AOK` | false (ELSE) | REWRITE/WRITE failure; needs an I/O error |
| line 525 (9000-TCATBALF-CLOSE) | `IF  TCATBALF-STATUS = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 530 (9000-TCATBALF-CLOSE) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 544 (9100-XREFFILE-CLOSE) | `IF  XREFFILE-STATUS = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 549 (9100-XREFFILE-CLOSE) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 562 (9200-DISCGRP-CLOSE) | `IF  DISCGRP-STATUS = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 567 (9200-DISCGRP-CLOSE) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 580 (9300-ACCTFILE-CLOSE) | `IF  ACCTFILE-STATUS  = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 585 (9300-ACCTFILE-CLOSE) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 598 (9400-TRANFILE-CLOSE) | `IF  TRANFILE-STATUS  = '00'` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 603 (9400-TRANFILE-CLOSE) | `IF  APPL-AOK` | false (ELSE) | OPEN/CLOSE failure; needs I/O fault injection |
| line 636 (9910-DISPLAY-IO-STATUS) | `IF  IO-STATUS NOT NUMERIC` | true | non-numeric or 9x file status; only on implementation-level I/O errors |
