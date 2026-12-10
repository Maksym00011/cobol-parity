       IDENTIFICATION DIVISION.
       PROGRAM-ID. CARDACCT.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT ACCTIN ASSIGN TO ACCTIN
               ORGANIZATION IS SEQUENTIAL.
           SELECT ACCTOUT ASSIGN TO ACCTOUT
               ORGANIZATION IS SEQUENTIAL.
       DATA DIVISION.
       FILE SECTION.
       FD  ACCTIN.
       01  ACCTIN-BUF              PIC X(300).
       FD  ACCTOUT.
       01  ACCTOUT-BUF             PIC X(33).
       WORKING-STORAGE SECTION.
       01  WS-EOF                  PIC X VALUE 'N'.
       COPY CVACT01Y.
       COPY ACCT-OUT.
       PROCEDURE DIVISION.
           OPEN INPUT ACCTIN OUTPUT ACCTOUT.
           PERFORM UNTIL WS-EOF = 'Y'
               READ ACCTIN INTO ACCOUNT-RECORD
                   AT END
                       MOVE 'Y' TO WS-EOF
                   NOT AT END
                       INITIALIZE ACCT-SUMMARY-RECORD
                       MOVE ACCT-ID TO OUT-ACCT-ID
                       MOVE ACCT-ACTIVE-STATUS TO OUT-STATUS
                       COMPUTE OUT-AVAIL-CREDIT =
                           ACCT-CREDIT-LIMIT - ACCT-CURR-BAL
                       IF ACCT-CURR-BAL > ACCT-CREDIT-LIMIT
                           MOVE 'Y' TO OUT-OVER-LIMIT
                       ELSE
                           MOVE 'N' TO OUT-OVER-LIMIT
                       END-IF
                       IF ACCT-CREDIT-LIMIT > 0 AND ACCT-CURR-BAL > 0
                           IF ACCT-CURR-BAL > ACCT-CREDIT-LIMIT
                               MOVE 999.99 TO OUT-UTIL-PCT
                           ELSE
                               COMPUTE OUT-UTIL-PCT =
                                   (ACCT-CURR-BAL * 100)
                                   / ACCT-CREDIT-LIMIT
                           END-IF
                       ELSE
                           MOVE 0 TO OUT-UTIL-PCT
                       END-IF
                       WRITE ACCTOUT-BUF FROM ACCT-SUMMARY-RECORD
               END-READ
           END-PERFORM.
           CLOSE ACCTIN ACCTOUT.
           STOP RUN.
