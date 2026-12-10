       IDENTIFICATION DIVISION.
       PROGRAM-ID. G02OVF.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-SMALL                PIC 9(4).
       LINKAGE SECTION.
       01  OVF-IN.
           05  IN-A                PIC 9(4).
           05  IN-B                PIC 9(4).
       01  OVF-OUT.
           05  OUT-SUM             PIC 9(5).
       PROCEDURE DIVISION USING OVF-IN OVF-OUT.
           COMPUTE WS-SMALL = IN-A + IN-B.
           MOVE WS-SMALL TO OUT-SUM.
           GOBACK.
