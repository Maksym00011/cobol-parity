       01  CARD-INT-IN.
           05  IN-ACCT-ID                        PIC 9(11).
           05  IN-GROUP-ID                       PIC X(10).
           05  IN-TRAN-CAT-BAL                   PIC S9(9)V99.
           05  IN-DIS-INT-RATE                   PIC S9(4)V99.
       01  CARD-INT-OUT.
           05  OUT-ACCT-ID                       PIC 9(11).
           05  OUT-MONTHLY-INT                   PIC S9(11)V99.
           05  OUT-NEW-BAL                       PIC S9(11)V99.
           05  OUT-INT-APPLIED                   PIC X(1).
