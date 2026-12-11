       01  TAX-REQ.
           05  REQ-REGION          PIC X(5).
           05  REQ-STATUS          PIC X(2).
               88  STATUS-EXEMPT   VALUE 'EX'.
           05  REQ-INCOME          PIC S9(7)V99.
           05  REQ-SURCHARGE       PIC 9(2)V999.
       01  TAX-RES.
           05  RES-TAX             PIC 9(9)V99.
           05  RES-CODE            PIC X(2).
