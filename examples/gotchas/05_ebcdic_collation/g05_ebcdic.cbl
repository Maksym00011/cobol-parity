       IDENTIFICATION DIVISION.
       PROGRAM-ID. G05EBCDIC.
       ENVIRONMENT DIVISION.
       CONFIGURATION SECTION.
       OBJECT-COMPUTER. IBM-Z
           PROGRAM COLLATING SEQUENCE IS EBCDIC-SEQ.
       SPECIAL-NAMES.
           ALPHABET EBCDIC-SEQ IS EBCDIC.
       DATA DIVISION.
       LINKAGE SECTION.
       01  EBC-IN.
           05  IN-LEFT             PIC X(4).
           05  IN-RIGHT            PIC X(4).
       01  EBC-OUT.
           05  OUT-CMP             PIC X(2).
       PROCEDURE DIVISION USING EBC-IN EBC-OUT.
           IF IN-LEFT < IN-RIGHT
               MOVE 'LT' TO OUT-CMP
           ELSE
               IF IN-LEFT > IN-RIGHT
                   MOVE 'GT' TO OUT-CMP
               ELSE
                   MOVE 'EQ' TO OUT-CMP
               END-IF
           END-IF.
           GOBACK.
