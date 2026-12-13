      * Layout of the DALYREJS reject file written by CBTRN02C.
      * Written for cobol-parity: the program defines this record inline
      * (REJECT-RECORD = DALYTRAN-RECORD + WS-VALIDATION-TRAILER).
       01  PARITY-REJECT-RECORD.
           05  REJ-TRAN-ID                 PIC X(16).
           05  REJ-TYPE-CD                 PIC X(02).
           05  REJ-CAT-CD                  PIC 9(04).
           05  REJ-SOURCE                  PIC X(10).
           05  REJ-DESC                    PIC X(100).
           05  REJ-AMT                     PIC S9(09)V99.
           05  REJ-MERCHANT-ID             PIC 9(09).
           05  REJ-MERCHANT-NAME           PIC X(50).
           05  REJ-MERCHANT-CITY           PIC X(50).
           05  REJ-MERCHANT-ZIP            PIC X(10).
           05  REJ-CARD-NUM                PIC X(16).
           05  REJ-ORIG-TS                 PIC X(26).
           05  REJ-PROC-TS                 PIC X(26).
           05  FILLER                      PIC X(20).
           05  REJ-FAIL-REASON             PIC 9(04).
           05  REJ-FAIL-REASON-DESC        PIC X(76).
