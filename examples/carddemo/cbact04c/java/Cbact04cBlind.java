import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.time.LocalDateTime;
import java.util.*;

/**
 * Java translation of CBACT04C (CardDemo interest calculator).
 * Faithful to GnuCOBOL 3.2 (-std=ibm -fsign=EBCDIC) behaviour, including the
 * original program's quirk that the last account processed is never rewritten.
 */
public class Cbact04cBlind {

    static final int TCAT_LEN = 50, XREF_LEN = 50, DISC_LEN = 50, ACCT_LEN = 300, TRAN_LEN = 350;

    // ---- files / state ----
    static List<byte[]> acctRecs;            // ACCOUNT-FILE contents in key order
    static Map<String, Integer> acctIndex;   // key -> position
    static Path acctPath;
    static boolean acctOpen = false;
    static OutputStream tranOut;
    static boolean tranOpen = false;

    // ---- working storage ----
    static byte[] tranCatBalRecord = new byte[TCAT_LEN];
    static byte[] cardXrefRecord = new byte[XREF_LEN];
    static byte[] disGroupRecord = new byte[DISC_LEN];
    static byte[] accountRecord = new byte[ACCT_LEN];
    static byte[] tranRecord = new byte[TRAN_LEN];  // WORKING-STORAGE without VALUE: binary zeros
    static byte[] wsLastAcctNum = spaces(11);
    static byte[] wsMonthlyInt = zeroSigned(11);
    static byte[] wsTotalInt = zeroSigned(11);
    static boolean wsFirstTime = true;
    static long wsTranidSuffix = 0;          // PIC 9(06)
    static byte[] parmDate = spaces(10);
    static byte[] db2Ts;

    public static void main(String[] args) throws Exception {
        // PARM
        String parm = System.getenv("PARITY_PARM");
        if (parm != null) {
            byte[] pb = parm.getBytes(StandardCharsets.UTF_8);
            System.arraycopy(pb, 0, parmDate, 0, Math.min(10, pb.length));
        }
        db2Ts = buildDb2Timestamp();

        System.out.println("START OF EXECUTION OF PROGRAM CBACT04C");

        // 0000-TCATBALF-OPEN
        List<byte[]> tcat = loadIndexed(resolve("TCATBALF"), TCAT_LEN, 0, 17);
        if (tcat == null) { System.out.println("ERROR OPENING TRANSACTION CATEGORY BALANCE"); abend(); }
        // 0100-XREFFILE-OPEN
        List<byte[]> xref = loadIndexed(resolve("XREFFILE"), XREF_LEN, 0, 16);
        if (xref == null) { System.out.println("ERROR OPENING CROSS REF FILE"); abend(); }
        Map<String, byte[]> xrefByAcct = new HashMap<>();
        for (byte[] r : xref) xrefByAcct.putIfAbsent(key(r, 25, 11), r);
        // 0200-DISCGRP-OPEN
        List<byte[]> disc = loadIndexed(resolve("DISCGRP"), DISC_LEN, 0, 16);
        if (disc == null) { System.out.println("ERROR OPENING DALY REJECTS FILE"); abend(); }
        Map<String, byte[]> discByKey = new HashMap<>();
        for (byte[] r : disc) discByKey.putIfAbsent(key(r, 0, 16), r);
        // 0300-ACCTFILE-OPEN (I-O)
        acctPath = resolve("ACCTFILE");
        acctRecs = loadIndexed(acctPath, ACCT_LEN, 0, 11);
        if (acctRecs == null) { System.out.println("ERROR OPENING ACCOUNT MASTER FILE"); abend(); }
        acctIndex = new HashMap<>();
        for (int i = 0; i < acctRecs.size(); i++) acctIndex.put(key(acctRecs.get(i), 0, 11), i);
        acctOpen = true;
        // 0400-TRANFILE-OPEN (OUTPUT)
        try {
            tranOut = new BufferedOutputStream(new FileOutputStream(resolve("TRANSACT").toFile()));
            tranOpen = true;
        } catch (IOException e) {
            System.out.println("ERROR OPENING TRANSACTION FILE");
            abend();
        }

        // Main loop. PERFORM UNTIL is test-before, so the ELSE branch
        // (final 1050-UPDATE-ACCOUNT) is never reached.
        int pos = 0;
        boolean eof = false;
        while (!eof) {
            // 1000-TCATBALF-GET-NEXT
            if (pos >= tcat.size()) { eof = true; break; }
            System.arraycopy(tcat.get(pos++), 0, tranCatBalRecord, 0, TCAT_LEN);

            if (!Arrays.equals(tranCatBalRecord, 0, 11, wsLastAcctNum, 0, 11)) {
                if (!wsFirstTime) {
                    updateAccount();
                } else {
                    wsFirstTime = false;
                }
                wsTotalInt = zeroSigned(11);
                System.arraycopy(tranCatBalRecord, 0, wsLastAcctNum, 0, 11);
                // 1100-GET-ACCT-DATA
                Integer ai = acctIndex.get(key(tranCatBalRecord, 0, 11));
                if (ai == null) {
                    System.out.println("ACCOUNT NOT FOUND: " + key(tranCatBalRecord, 0, 11));
                    System.out.println("ERROR READING ACCOUNT FILE");
                    abend();
                }
                System.arraycopy(acctRecs.get(ai), 0, accountRecord, 0, ACCT_LEN);
                // 1110-GET-XREF-DATA (alternate key)
                byte[] xr = xrefByAcct.get(key(tranCatBalRecord, 0, 11));
                if (xr == null) {
                    System.out.println("ACCOUNT NOT FOUND: " + key(tranCatBalRecord, 0, 11));
                    System.out.println("ERROR READING XREF FILE");
                    abend();
                }
                System.arraycopy(xr, 0, cardXrefRecord, 0, XREF_LEN);
            }
            // build disclosure-group key: group id (10) + type (2) + cat (4)
            byte[] dkey = new byte[16];
            System.arraycopy(accountRecord, 112, dkey, 0, 10);
            System.arraycopy(tranCatBalRecord, 11, dkey, 10, 2);
            System.arraycopy(tranCatBalRecord, 13, dkey, 12, 4);
            // 1200-GET-INTEREST-RATE
            byte[] dr = discByKey.get(key(dkey, 0, 16));
            if (dr != null) {
                System.arraycopy(dr, 0, disGroupRecord, 0, DISC_LEN);
            } else {
                // status 23: record area untouched, retry with DEFAULT group
                System.arraycopy("DEFAULT   ".getBytes(StandardCharsets.ISO_8859_1), 0, dkey, 0, 10);
                byte[] dd = discByKey.get(key(dkey, 0, 16));
                if (dd == null) {
                    System.out.println("ERROR READING DEFAULT DISCLOSURE GROUP");
                    abend();
                }
                System.arraycopy(dd, 0, disGroupRecord, 0, DISC_LEN);
            }
            long rate = parseSigned(disGroupRecord, 16, 6);
            if (rate != 0) {
                // 1300-COMPUTE-INTEREST: (bal * rate) / 1200, truncated to 2 decimals
                long bal = parseSigned(tranCatBalRecord, 17, 11);
                long monthly = (bal * rate) / 120000L; // cents, truncation toward zero
                wsMonthlyInt = storeSigned(monthly, 11);
                long total = parseSigned(wsTotalInt, 0, 11) + parseSigned(wsMonthlyInt, 0, 11);
                wsTotalInt = storeSigned(total, 11);
                writeTx();
                // 1400-COMPUTE-FEES: not implemented
            }
        }

        // close files
        closeAll();
        System.out.println("END OF EXECUTION OF PROGRAM CBACT04C");
        System.exit(0);
    }

    // 1050-UPDATE-ACCOUNT
    static void updateAccount() {
        long bal = parseSigned(accountRecord, 12, 12) + parseSigned(wsTotalInt, 0, 11);
        System.arraycopy(storeSigned(bal, 12), 0, accountRecord, 12, 12);
        System.arraycopy(zeroSigned(12), 0, accountRecord, 78, 12);
        System.arraycopy(zeroSigned(12), 0, accountRecord, 90, 12);
        Integer idx = acctIndex.get(key(accountRecord, 0, 11));
        if (idx == null) {
            System.out.println("ERROR RE-WRITING ACCOUNT FILE");
            abend();
        }
        acctRecs.set(idx, accountRecord.clone());
    }

    // 1300-B-WRITE-TX
    static void writeTx() {
        wsTranidSuffix = (wsTranidSuffix + 1) % 1000000L;
        System.arraycopy(parmDate, 0, tranRecord, 0, 10);
        System.arraycopy(String.format("%06d", wsTranidSuffix).getBytes(StandardCharsets.ISO_8859_1), 0, tranRecord, 10, 6);
        put(tranRecord, 16, 2, "01");
        put(tranRecord, 18, 4, "0005");
        put(tranRecord, 22, 10, "System");
        // STRING into TRAN-DESC: only the first 24 bytes are touched
        put(tranRecord, 32, 13, "Int. for a/c ");
        System.arraycopy(accountRecord, 0, tranRecord, 45, 11);
        System.arraycopy(wsMonthlyInt, 0, tranRecord, 132, 11);
        put(tranRecord, 143, 9, "000000000");
        put(tranRecord, 152, 50, "");
        put(tranRecord, 202, 50, "");
        put(tranRecord, 252, 10, "");
        System.arraycopy(cardXrefRecord, 0, tranRecord, 262, 16);
        System.arraycopy(db2Ts, 0, tranRecord, 278, 26);
        System.arraycopy(db2Ts, 0, tranRecord, 304, 26);
        try {
            tranOut.write(tranRecord);
        } catch (IOException e) {
            System.out.println("ERROR WRITING TRANSACTION RECORD");
            abend();
        }
    }

    static byte[] buildDb2Timestamp() {
        String now = System.getenv("PARITY_NOW");
        LocalDateTime t;
        try {
            t = (now != null && !now.isBlank()) ? LocalDateTime.parse(now.trim()) : LocalDateTime.now();
        } catch (Exception e) {
            t = LocalDateTime.now();
        }
        int hund = t.getNano() / 10_000_000;
        String s = String.format("%04d-%02d-%02d-%02d.%02d.%02d.%02d0000",
                t.getYear(), t.getMonthValue(), t.getDayOfMonth(),
                t.getHour(), t.getMinute(), t.getSecond(), hund);
        return s.getBytes(StandardCharsets.ISO_8859_1);
    }

    static void closeAll() {
        if (tranOpen) {
            try { tranOut.flush(); tranOut.close(); } catch (IOException ignored) { }
            tranOpen = false;
        }
        if (acctOpen) {
            try (OutputStream o = new BufferedOutputStream(new FileOutputStream(acctPath.toFile()))) {
                for (byte[] r : acctRecs) o.write(r);
            } catch (IOException ignored) { }
            acctOpen = false;
        }
    }

    // 9999-ABEND-PROGRAM
    static void abend() {
        System.out.println("ABENDING PROGRAM");
        System.out.flush();
        closeAll();
        System.err.println("PARITY-ABEND U999");
        System.err.flush();
        System.exit(16);
    }

    // ---- helpers ----

    static Path resolve(String dd) {
        String v = System.getenv("DD_" + dd);
        if (v == null || v.isEmpty()) v = System.getenv("dd_" + dd);
        if (v == null || v.isEmpty()) v = System.getenv(dd);
        if (v == null || v.isEmpty()) v = dd;
        return Paths.get(v);
    }

    /** Loads an indexed dataset: sorted by primary key (unsigned bytes), duplicates dropped (first kept). Null if it cannot be opened. */
    static List<byte[]> loadIndexed(Path p, int len, int koff, int klen) {
        byte[] all;
        try {
            if (!Files.isRegularFile(p)) return null;
            all = Files.readAllBytes(p);
        } catch (IOException e) {
            return null;
        }
        List<byte[]> recs = new ArrayList<>();
        for (int i = 0; i + len <= all.length; i += len) recs.add(Arrays.copyOfRange(all, i, i + len));
        recs.sort((a, b) -> Arrays.compareUnsigned(a, koff, koff + klen, b, koff, koff + klen));
        List<byte[]> out = new ArrayList<>();
        byte[] prev = null;
        for (byte[] r : recs) {
            if (prev != null && Arrays.equals(prev, koff, koff + klen, r, koff, koff + klen)) continue;
            out.add(r);
            prev = r;
        }
        return out;
    }

    static String key(byte[] b, int off, int len) {
        return new String(b, off, len, StandardCharsets.ISO_8859_1);
    }

    static byte[] spaces(int n) {
        byte[] b = new byte[n];
        Arrays.fill(b, (byte) ' ');
        return b;
    }

    static byte[] zeroSigned(int n) {
        return storeSigned(0, n);
    }

    static void put(byte[] dst, int off, int len, String s) {
        byte[] sb = s.getBytes(StandardCharsets.ISO_8859_1);
        for (int i = 0; i < len; i++) dst[off + i] = i < sb.length ? sb[i] : (byte) ' ';
    }

    static final String POS = "{ABCDEFGHI";
    static final String NEG = "}JKLMNOPQR";

    /** Decodes a signed zoned-decimal field (trailing EBCDIC overpunch sign) as GnuCOBOL does. */
    static long parseSigned(byte[] b, int off, int len) {
        long v = 0;
        boolean neg = false;
        for (int i = 0; i < len; i++) {
            int c = b[off + i] & 0xFF;
            int d;
            if (i == len - 1) {
                int pi = POS.indexOf(c), ni = NEG.indexOf(c);
                if (c >= '0' && c <= '9') d = c - '0';
                else if (pi >= 0) d = pi;
                else if (ni >= 0) { d = ni; neg = true; }
                else d = c & 0x0F;
            } else {
                d = c & 0x0F;
            }
            v = v * 10 + d;
        }
        return neg ? -v : v;
    }

    /** Stores a value (in units of the field's last digit) into a signed zoned field of n digits, truncating high-order digits. */
    static byte[] storeSigned(long value, int n) {
        boolean neg = value < 0;
        long mag = Math.abs(value);
        long mod = 1;
        for (int i = 0; i < n; i++) mod *= 10;
        mag %= mod;
        byte[] b = new byte[n];
        for (int i = n - 1; i >= 0; i--) {
            b[i] = (byte) ('0' + (mag % 10));
            mag /= 10;
        }
        int last = b[n - 1] - '0';
        b[n - 1] = (byte) (neg ? NEG.charAt(last) : POS.charAt(last));
        return b;
    }
}
