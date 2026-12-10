       IDENTIFICATION DIVISION.
       PROGRAM-ID. G06COMP3.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT INFILE ASSIGN TO INFILE
               ORGANIZATION IS SEQUENTIAL.
           SELECT OUTFILE ASSIGN TO OUTFILE
               ORGANIZATION IS SEQUENTIAL.
       DATA DIVISION.
       FILE SECTION.
       FD  INFILE.
       01  IN-REC-BUF              PIC X(14).
       FD  OUTFILE.
       01  OUT-REC-BUF             PIC X(11).
       WORKING-STORAGE SECTION.
       01  WS-EOF                  PIC X VALUE 'N'.
       COPY COMP3-IO.
       PROCEDURE DIVISION.
           OPEN INPUT INFILE OUTPUT OUTFILE.
           PERFORM UNTIL WS-EOF = 'Y'
               READ INFILE INTO PACKED-IN
                   AT END
                       MOVE 'Y' TO WS-EOF
                   NOT AT END
                       MOVE IN-ACCT TO OUT-ACCT
                       IF IN-BAL > 0
                           COMPUTE OUT-INT = (IN-BAL * IN-RATE) / 1200
                       ELSE
                           MOVE 0 TO OUT-INT
                       END-IF
                       WRITE OUT-REC-BUF FROM PACKED-OUT
               END-READ
           END-PERFORM.
           CLOSE INFILE OUTFILE.
           STOP RUN.
