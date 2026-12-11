       01  LOAN-REQ.
           05  REQ-PRODUCT         PIC X(4).
               88  PROD-MORT       VALUE 'MORT'.
               88  PROD-AUTO       VALUE 'AUTO'.
               88  PROD-PERS       VALUE 'PERS'.
           05  REQ-SCORE           PIC 9(3).
           05  REQ-AMOUNT          PIC S9(7)V99.
           05  REQ-DTI             PIC 9(2)V99.
           05  REQ-TERM            PIC 9(3).
       01  LOAN-RES.
           05  RES-TIER            PIC X(2).
           05  RES-APR             PIC 9(2)V99.
