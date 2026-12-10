       IDENTIFICATION DIVISION.
       PROGRAM-ID. FEECALC.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-RAW-FEE              PIC 9(7)V99.
       LINKAGE SECTION.
       COPY FEE-IO.
       PROCEDURE DIVISION USING FEE-REQUEST FEE-RESPONSE.
       MAIN-CALC.
           IF REQ-AMOUNT <= 0
               MOVE 0 TO RES-FEE
               MOVE 0 TO RES-NET-AMOUNT
               MOVE 'ER' TO RES-STATUS
               GOBACK
           END-IF.

           COMPUTE WS-RAW-FEE = (REQ-AMOUNT * REQ-RATE-BPS) / 10000.

           IF REQ-TIER = 'GOLD'
               COMPUTE WS-RAW-FEE = WS-RAW-FEE * 0.75
           END-IF.

           IF WS-RAW-FEE < REQ-MIN-FEE
               MOVE REQ-MIN-FEE TO WS-RAW-FEE
           END-IF.

           IF REQ-MAX-FEE > 0 AND WS-RAW-FEE > REQ-MAX-FEE
               MOVE REQ-MAX-FEE TO WS-RAW-FEE
           END-IF.

           MOVE WS-RAW-FEE TO RES-FEE.
           COMPUTE RES-NET-AMOUNT = REQ-AMOUNT - RES-FEE.
           MOVE 'OK' TO RES-STATUS.
           GOBACK.
