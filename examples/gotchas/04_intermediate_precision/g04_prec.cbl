       IDENTIFICATION DIVISION.
       PROGRAM-ID. G04PREC.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-STEP1                PIC 9(6)V99.
       LINKAGE SECTION.
       01  PREC-IN.
           05  IN-AMT              PIC 9(6)V99.
           05  IN-BPS              PIC 9(4).
           05  IN-DISC-PCT         PIC 9(2).
       01  PREC-OUT.
           05  OUT-FINAL           PIC 9(6)V99.
       PROCEDURE DIVISION USING PREC-IN PREC-OUT.
           COMPUTE WS-STEP1 = (IN-AMT * IN-BPS) / 10000.
           COMPUTE OUT-FINAL = (WS-STEP1 * IN-DISC-PCT) / 100.
           GOBACK.
