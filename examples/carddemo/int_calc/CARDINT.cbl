       IDENTIFICATION DIVISION.
       PROGRAM-ID. CARDINT.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT INTIN ASSIGN TO INTIN
               ORGANIZATION IS SEQUENTIAL.
           SELECT INTOUT ASSIGN TO INTOUT
               ORGANIZATION IS SEQUENTIAL.
       DATA DIVISION.
       FILE SECTION.
       FD  INTIN.
       01  INTIN-BUF               PIC X(38).
       FD  INTOUT.
       01  INTOUT-BUF              PIC X(38).
       WORKING-STORAGE SECTION.
       01  WS-EOF                  PIC X VALUE 'N'.
       01  WS-MONTHLY-INT          PIC S9(11)V99.
       COPY INT-IO.
       PROCEDURE DIVISION.
           OPEN INPUT INTIN OUTPUT INTOUT.
           PERFORM UNTIL WS-EOF = 'Y'
               READ INTIN INTO CARD-INT-IN
                   AT END
                       MOVE 'Y' TO WS-EOF
                   NOT AT END
                       INITIALIZE CARD-INT-OUT
                       MOVE IN-ACCT-ID TO OUT-ACCT-ID
                       IF IN-TRAN-CAT-BAL > 0 AND
                          IN-DIS-INT-RATE NOT = 0
                           COMPUTE WS-MONTHLY-INT =
                               (IN-TRAN-CAT-BAL * IN-DIS-INT-RATE)
                               / 1200
                           MOVE WS-MONTHLY-INT TO OUT-MONTHLY-INT
                           COMPUTE OUT-NEW-BAL =
                               IN-TRAN-CAT-BAL + WS-MONTHLY-INT
                           MOVE 'Y' TO OUT-INT-APPLIED
                       ELSE
                           MOVE 0 TO OUT-MONTHLY-INT
                           MOVE IN-TRAN-CAT-BAL TO OUT-NEW-BAL
                           MOVE 'N' TO OUT-INT-APPLIED
                       END-IF
                       WRITE INTOUT-BUF FROM CARD-INT-OUT
               END-READ
           END-PERFORM.
           CLOSE INTIN INTOUT.
           STOP RUN.
