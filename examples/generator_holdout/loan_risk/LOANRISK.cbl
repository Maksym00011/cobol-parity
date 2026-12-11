       IDENTIFICATION DIVISION.
       PROGRAM-ID. LOANRISK.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-APR                  PIC 9(2)V99 VALUE 0.
       LINKAGE SECTION.
       COPY LOAN-IO.
       PROCEDURE DIVISION USING LOAN-REQ LOAN-RES.
       MAIN-PARA.
           IF REQ-AMOUNT <= 0
               MOVE 'RJ' TO RES-TIER
               MOVE 0 TO RES-APR
               GOBACK
           END-IF.
           EVALUATE TRUE
               WHEN REQ-SCORE >= 780
                   MOVE 'A1' TO RES-TIER
                   MOVE 4.50 TO WS-APR
               WHEN REQ-SCORE >= 700
                   MOVE 'B1' TO RES-TIER
                   MOVE 6.25 TO WS-APR
               WHEN REQ-SCORE >= 620
                   MOVE 'C1' TO RES-TIER
                   MOVE 9.75 TO WS-APR
               WHEN OTHER
                   MOVE 'D1' TO RES-TIER
                   MOVE 14.50 TO WS-APR
           END-EVALUATE.
           EVALUATE REQ-PRODUCT
               WHEN 'MORT'
                   IF REQ-TERM = 360
                       ADD 0.50 TO WS-APR
                   ELSE
                       SUBTRACT 0.25 FROM WS-APR
                   END-IF
               WHEN 'AUTO'
                   SUBTRACT 0.50 FROM WS-APR
               WHEN 'PERS'
                   ADD 1.25 TO WS-APR
               WHEN OTHER
                   ADD 2.00 TO WS-APR
           END-EVALUATE.
           IF REQ-AMOUNT > 25000.00
               IF REQ-DTI > 43.50
                   ADD 1.50 TO WS-APR
               ELSE
                   ADD 0.25 TO WS-APR
               END-IF
           END-IF.
           MOVE WS-APR TO RES-APR.
           GOBACK.
