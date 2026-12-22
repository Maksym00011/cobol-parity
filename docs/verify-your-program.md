# Verify your own program

This guide takes one COBOL batch program and one Java translation of it from nothing to a verdict. You write a contract, a YAML file that describes the program's datasets, and `cobol-parity` does the rest: it generates inputs, runs both programs and compares every output field.

The example is [`examples/tutorial/`](../examples/tutorial/): `SHIPFEE` reads orders, looks up each customer in an indexed file and writes an invoice with the shipping fee. Every command and result below comes from that folder, and the tests run them.

## Will it work for my program?

It should if the program:

- is a **batch program** that reads and writes sequential or indexed (VSAM KSDS) files;
- has **fixed-length records**;
- is a single fixed-format source file. Copybooks are fine. `CALL 'CEE3ABD'` is provided; other called programs are not.

Not supported today: `EXEC SQL` (DB2), `EXEC CICS`, called subprograms, variable-length records, relative files. `job check` stops with a message when it finds embedded SQL or CICS, or a call to another program.

The COBOL runs under GnuCOBOL, not IBM Enterprise COBOL. Treat the result as strong evidence, not as mainframe sign-off.

## 0. Install

With Docker nothing else is needed. The first build compiles GnuCOBOL and takes several minutes:

```bash
docker build -t cobol-parity https://github.com/Maksym00011/cobol-parity.git
```

Then define a shortcut that runs the tool on the current folder:

```bash
parity() { docker run --rm --user "$(id -u):$(id -g)" -v "$PWD:/work" cobol-parity "$@"; }
```

To follow along, clone the repository and work in the tutorial folder:

```bash
git clone https://github.com/Maksym00011/cobol-parity.git && cd cobol-parity/examples/tutorial
```

Without Docker, install as described in the [README](../README.md#quickstart) and use `cobol-parity` wherever this guide says `parity`.

## 1. Collect the files

```
SHIPFEE.cbl        the program, unmodified
cpy/               its copybooks
contract.yaml      you write this (step 2)
java/ShipFee.java  the translation to check (step 5)
data/              optional: your own input data
```

Each dataset needs a copybook that describes its record. If the program declares a record inline, copy that declaration into a small copybook of your own. The program itself stays untouched.

## 2. Write the contract

```yaml
name: tutorial_shipfee
program_id: SHIPFEE
source: SHIPFEE.cbl
copybook_dirs: [cpy]
copybooks: [cpy/ORDER.cpy, cpy/CUSTOMER.cpy, cpy/INVOICE.cpy]
sign_encoding: ebcdic

datasets:
  - dd_name: ORDERS
    direction: input
    organization: sequential
    record: ORDER-RECORD
  - dd_name: CUSTFILE
    direction: input
    organization: indexed
    record: CUSTOMER-RECORD
    key: CUST-ID
  - dd_name: INVOICES
    direction: output
    organization: sequential
    record: INVOICE-RECORD

generator:
  domains:
    # The same customer ids must appear in both files, or no lookup ever succeeds.
    customer: [ORDERS.ORDER-CUST-ID, CUSTFILE.CUST-ID]
```

| Setting | What to put there |
|---|---|
| `dd_name` | The name in `SELECT … ASSIGN TO`. For `UT-S-ORDERS`, use `ORDERS`. |
| `direction` | `input`, `output`, or `io` for a file the program updates in place. |
| `record` | The `01` level name in one of the `copybooks`. |
| `key` | For indexed files: a field, or a list of adjacent fields. Other keys go in `alternate_keys`. |
| `sign_encoding` | `ebcdic` when signed `DISPLAY` numbers end in `{`, `A`–`I`, `}` or `J`–`R`, as in converted mainframe data. |
| `generator.domains` | Fields that hold the same kind of value in different files, such as a customer id. |

Optional settings, shown in the [CBTRN02C](../examples/carddemo/cbtrn02c/contract.yaml) and [CBACT04C](../examples/carddemo/cbact04c/contract.yaml) contracts:

- `parm`: the JCL `PARM` text.
- `frozen_clock`: a fixed date and time, needed if the program reads the clock.
- `timeout_seconds`: the limit for one run, 60 by default.
- `compare.fields`: skip a field (`ignore: true`) or compare only its first characters (`prefix: 19`).

## 3. Check the contract

No Java yet. This compiles the program and runs it on a few scenarios:

```bash
parity job check --contract contract.yaml --data data
```

```
| Dataset  | Direction | Organization | Record          | Length | Primary key (offset, length) |
| ORDERS   | input     | sequential   | ORDER-RECORD    | 20     | -    |
| CUSTFILE | input     | indexed      | CUSTOMER-RECORD | 20     | 0, 5 |
| INVOICES | output    | sequential   | INVOICE-RECORD  | 20     | -    |

| Scenario | Input records          | Result | Output records |
| 0        | ORDERS 3, CUSTFILE 2   | RC 4   | INVOICES 2     |
```

**Compare the Length column with the record lengths in your JCL or file definitions.** A wrong length is the one mistake the tool cannot always notice: the program still runs, on shifted data.

`--data` is optional. The folder holds one file per input dataset:

- `ORDERS.txt`: one record per line; short lines are padded with spaces;
- or `ORDERS.dat`: fixed-length records with no separators.

Text must already be converted from EBCDIC to ASCII. Convert field by field if the records contain `COMP` or `COMP-3`, because a plain text conversion destroys those bytes. Use anonymised data: `--save-failures` (step 6) writes input records to disk in readable form.

## 4. Check that the scenarios reach the whole program

```bash
parity job coverage --contract contract.yaml
```

```
- Decision outcomes covered: 6 / 6 (100.0%)
```

This matters as much as the comparison. If a branch never runs, the verdict says nothing about it.

Anything listed under **Not covered** has one of two causes:

- **The inputs never line up.** Two files usually need a shared domain. Add it under `generator.domains`.
- **No input can reach it**, for example a failed `OPEN`. Exclude it, with a reason:

```yaml
coverage:
  exclude:
    - paragraph: 0000-OPEN-FILES
      outcome: "false*"
      reason: OPEN failure; needs I/O fault injection
```

If a run does take an excluded outcome, the report says so and the command fails.

## 5. Prepare the Java translation

The translation is one `.java` file using only the JDK, with a `main` method and a class named like the file. The tool passes everything through the environment:

| | |
|---|---|
| Files | `DD_ORDERS`, `DD_CUSTFILE`, … hold the paths. Files contain fixed-length records with no line breaks. Indexed inputs are sorted by primary key. |
| Updated files (`io`) | Rewrite the same path with the final content. |
| `PARM` and clock | `PARITY_PARM`, and `PARITY_NOW` in the form `2022-07-18T10:30:00`. |
| Return code | The process exit status. |
| Abend | Print `PARITY-ABEND U<code>` to stderr and exit with status 16. |

If your translation is a service or uses a framework, write a small `main` class that maps these files to it. For now, the code it calls has to be in the same file.

## 6. Compare

[`ShipFeeFirst.java`](../examples/tutorial/java/ShipFeeFirst.java) is a reasonable first translation:

```bash
parity job verify --contract contract.yaml --java java/ShipFeeFirst.java --data data --save-failures failures
```

```
- Matching scenarios: 59 / 201
- Verdict: DIFFERENCES FOUND

| Dataset  | Field       | Kind                         | Scenarios | First example (scenario / record: expected -> actual) |
| INVOICES | INV-FEE     | numeric delta                | 81        | #0 / 0: 41.62 -> 41.63 |
| INVOICES | FILE-LENGTH | not a whole number of records | 44       | #4 / None: records of 20 bytes -> 62 bytes in total |
| JOB      | RETURN-CODE | return code differs          | 28        | #0 / None: 4 -> 0 |
```

Differences with the same symptom are grouped, so 142 failing scenarios become three things to look at:

1. **41.62 became 41.63.** `COMPUTE` without `ROUNDED` truncates. The Java rounds half up.
2. **The file has the wrong length.** A large fee does not fit `PIC S9(5)V99`. COBOL drops the leading digits; the Java writes a longer number and shifts the rest of the file.
3. **The return code is 0 instead of 4.** The Java skips unknown customers but does not report them.

Scenario 0 is your own data; the rest are generated. `--save-failures` writes the input, the expected output and the actual output of one failing scenario per group as JSON, for example `failures/scenario-0/actual/INVOICES.json`.

[`ShipFee.java`](../examples/tutorial/java/ShipFee.java) fixes all three:

```bash
parity job verify --contract contract.yaml --java java/ShipFee.java --data data --count 500
```

```
- Matching scenarios: 501 / 501
- Verdict: EQUIVALENT on all scenarios
```

The original behaviour is not always what the business wants. The dropped digits above are arguably a bug in the COBOL. The report makes the difference visible, and whether to keep it is your decision. If you change it on purpose, exclude that field with `compare.fields` and record why.

## In CI

The exit code is 0 when everything matches, 1 when differences are found (or outcomes are not covered) and 2 when the tool could not run. `--report file.md` also saves the report. The same `--seed` gives the same scenarios.

## If something goes wrong

| What you see | Likely cause |
|---|---|
| `No SELECT ... ASSIGN TO … matches these contract datasets` | `dd_name` is misspelled. The message lists the names the program uses. |
| `Record … not found in contract copybooks` | The copybook is missing from `copybooks`, or `record` is not its `01` name. |
| `Unsupported PIC clause` or `Unsupported COBOL clause` | Edited pictures (`ZZ9.99`), `COMP-1` and similar are not modelled. Neither are `OCCURS` on a group or `OCCURS … DEPENDING ON`, which have their own messages. In your own copy of the copybook, describe the field as `PIC X(n)` with the same number of bytes. It is then compared as text. |
| `GnuCOBOL compilation failed` | The compiler's message follows. Often a missing copybook, or IBM syntax that GnuCOBOL does not accept. |
| `timed out` | The program is looping, often because an `OPEN` failed and the end of the file never comes. |
| Every scenario ends early or rejects everything | The files do not share values. Add a domain (step 4). |
| `not reproduced byte for byte` | Your data has text in a `FILLER`, or numbers in an unusual encoding. The tool normalises both before running, so the programs do not see those exact bytes. |

If it still does not work, please [open an issue](https://github.com/Maksym00011/cobol-parity/issues). The program is usually confidential, but the `job check` output and the message are often enough.
