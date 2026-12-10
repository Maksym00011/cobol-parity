       IDENTIFICATION DIVISION.
       PROGRAM-ID. G03SIGN.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-DIFF                 PIC 9(5)V99.
       LINKAGE SECTION.
       01  SIGN-IN.
           05  IN-A                PIC 9(5)V99.
           05  IN-B                PIC 9(5)V99.
       01  SIGN-OUT.
           05  OUT-DIFF            PIC S9(5)V99.
       PROCEDURE DIVISION USING SIGN-IN SIGN-OUT.
           COMPUTE WS-DIFF = IN-A - IN-B.
           MOVE WS-DIFF TO OUT-DIFF.
           GOBACK.
