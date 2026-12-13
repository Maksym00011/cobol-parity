# Task: translate CBTRN02C.cbl (IBM Enterprise COBOL batch job) to Java

Deliverable: ONE file `Cbtrn02cBlind.java` (class `Cbtrn02cBlind`, with `main`) in this folder.
Java 21, standard library only. It will be run against the original COBOL program on many
generated input scenarios and every output byte must match.

## How the job is run (both COBOL and Java see the same environment)

- The COBOL oracle is the unmodified program compiled with GnuCOBOL 3.2
  (`cobc -std=ibm -fsign=EBCDIC`). The datasets are described in `contract.yaml`;
  record layouts are the copybooks in `cpy/` (`DALYREJS.cpy` describes the reject record
  the program builds inline).
- Every dataset path is in environment variable `DD_<DDNAME>` (e.g. `DD_DALYTRAN`).
- Files are flat fixed-length records with no separators (record length = copybook length).
- Indexed (VSAM KSDS) inputs are given sorted by primary key.
- After the run, every indexed dataset with direction `output` or `io` must contain its final
  records in primary-key order (the file is compared as a whole; write it at the end or keep
  it up to date, either is fine). Sequential outputs must contain the records in the order
  the program writes them.
- There is no JCL PARM for this step.
- `PARITY_NOW` holds the frozen clock as ISO local date-time, e.g. `2022-07-18T10:30:00`;
  use it wherever the program reads the current date/time.
- Numeric DISPLAY fields use EBCDIC overpunch signs in ASCII data: last digit
  `{ABCDEFGHI` = +0..+9, `}JKLMNOPQR` = -0..-9.
- An abend (CALL 'CEE3ABD') must be reproduced as: print `PARITY-ABEND U<code>` to stderr
  and exit with status 16. On abend the runtime still closes the files: records already
  written or rewritten stay as they are at that point.
- Return code: the process exit status must equal the program's RETURN-CODE.
- Timestamp fields listed under `compare.fields` are compared on their first 19 characters.
- DISPLAY output (stdout) is not compared.

Be faithful to what the COBOL code actually does on this runtime, not to what it looks like
it intends.
