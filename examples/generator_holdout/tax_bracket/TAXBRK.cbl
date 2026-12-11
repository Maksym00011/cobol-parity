       IDENTIFICATION DIVISION.
       PROGRAM-ID. TAXBRK.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-RATE                 PIC 9(3) VALUE 0.
       01  WS-EFF-RATE             PIC 9(3)V999 VALUE 0.
       LINKAGE SECTION.
       COPY TAX-IO.
       PROCEDURE DIVISION USING TAX-REQ TAX-RES.
       MAIN-PARA.
           IF REQ-INCOME <= 0
               MOVE 0 TO RES-TAX
               MOVE 'ER' TO RES-CODE
               GOBACK
           END-IF.
           IF STATUS-EXEMPT
               MOVE 0 TO RES-TAX
               MOVE 'EX' TO RES-CODE
               GOBACK
           END-IF.
           EVALUATE REQ-REGION
               WHEN 'NORTH'
                   MOVE 10 TO WS-RATE
               WHEN 'SOUTH'
                   MOVE 12 TO WS-RATE
               WHEN 'EAST'
                   MOVE 14 TO WS-RATE
               WHEN 'WEST'
                   MOVE 16 TO WS-RATE
               WHEN 'INTL'
                   MOVE 20 TO WS-RATE
               WHEN OTHER
                   MOVE 18 TO WS-RATE
           END-EVALUATE.
           IF REQ-INCOME > 2500.00
               ADD 5 TO WS-RATE
               IF REQ-INCOME > 12500.00
                   ADD 5 TO WS-RATE
                   IF REQ-INCOME >= 50000.00
                       ADD 5 TO WS-RATE
                   END-IF
               END-IF
           END-IF.
           COMPUTE WS-EFF-RATE = WS-RATE + REQ-SURCHARGE.
           COMPUTE RES-TAX = (REQ-INCOME * WS-EFF-RATE) / 100.
           MOVE 'OK' TO RES-CODE.
           GOBACK.
