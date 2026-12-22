      * Tutorial program for docs/verify-your-program.md.
      * Prices each order's shipping from the customer's rate.
       IDENTIFICATION DIVISION.
       PROGRAM-ID. SHIPFEE.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT ORDER-FILE ASSIGN TO ORDERS
               ORGANIZATION IS SEQUENTIAL
               FILE STATUS IS WS-ORDER-STATUS.
           SELECT CUST-FILE ASSIGN TO CUSTFILE
               ORGANIZATION IS INDEXED
               ACCESS MODE IS RANDOM
               RECORD KEY IS CUST-ID
               FILE STATUS IS WS-CUST-STATUS.
           SELECT INVOICE-FILE ASSIGN TO INVOICES
               ORGANIZATION IS SEQUENTIAL
               FILE STATUS IS WS-INV-STATUS.
       DATA DIVISION.
       FILE SECTION.
       FD  ORDER-FILE.
           COPY ORDER.
       FD  CUST-FILE.
           COPY CUSTOMER.
       FD  INVOICE-FILE.
           COPY INVOICE.
       WORKING-STORAGE SECTION.
       01  WS-ORDER-STATUS         PIC XX.
       01  WS-CUST-STATUS          PIC XX.
       01  WS-INV-STATUS           PIC XX.
       01  WS-EOF                  PIC X     VALUE 'N'.
       01  WS-FEE                  PIC S9(5)V99.
       PROCEDURE DIVISION.
       0000-MAIN.
           OPEN INPUT ORDER-FILE CUST-FILE
                OUTPUT INVOICE-FILE
           PERFORM 1000-NEXT-ORDER
           PERFORM UNTIL WS-EOF = 'Y'
               PERFORM 2000-PRICE-ORDER
               PERFORM 1000-NEXT-ORDER
           END-PERFORM
           CLOSE ORDER-FILE CUST-FILE INVOICE-FILE
           GOBACK.

       1000-NEXT-ORDER.
           READ ORDER-FILE
               AT END MOVE 'Y' TO WS-EOF
           END-READ.

       2000-PRICE-ORDER.
           MOVE ORDER-CUST-ID TO CUST-ID
           READ CUST-FILE
               INVALID KEY
                   MOVE 4 TO RETURN-CODE
               NOT INVALID KEY
                   PERFORM 2100-WRITE-INVOICE
           END-READ.

       2100-WRITE-INVOICE.
           COMPUTE WS-FEE = ORDER-WEIGHT * CUST-RATE
           IF CUST-TYPE = 'G'
               COMPUTE WS-FEE = WS-FEE * 0.9
           END-IF
           MOVE SPACES TO INVOICE-RECORD
           MOVE ORDER-ID TO INV-ORDER-ID
           MOVE ORDER-CUST-ID TO INV-CUST-ID
           MOVE WS-FEE TO INV-FEE
           WRITE INVOICE-RECORD.
