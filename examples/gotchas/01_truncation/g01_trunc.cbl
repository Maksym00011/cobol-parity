       IDENTIFICATION DIVISION.
       PROGRAM-ID. G01TRUNC.
       DATA DIVISION.
       LINKAGE SECTION.
       01  TRUNC-IN.
           05  IN-AMT              PIC 9(5)V99.
           05  IN-PCT              PIC 9(2)V99.
       01  TRUNC-OUT.
           05  OUT-RES             PIC 9(5)V99.
       PROCEDURE DIVISION USING TRUNC-IN TRUNC-OUT.
           COMPUTE OUT-RES = (IN-AMT * IN-PCT) / 100.
           GOBACK.
