       01  FEE-REQUEST.
           05  REQ-AMOUNT          PIC S9(7)V99.
           05  REQ-RATE-BPS        PIC 9(4).
           05  REQ-TIER            PIC X(4).
           05  REQ-MIN-FEE         PIC 9(3)V99.
           05  REQ-MAX-FEE         PIC 9(5)V99.
       01  FEE-RESPONSE.
           05  RES-FEE             PIC 9(7)V99.
           05  RES-NET-AMOUNT      PIC S9(7)V99.
           05  RES-STATUS          PIC X(2).
