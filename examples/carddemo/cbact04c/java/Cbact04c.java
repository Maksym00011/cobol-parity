import java.io.IOException;
import java.math.BigDecimal;
import java.math.BigInteger;
import java.math.RoundingMode;
import java.nio.charset.Charset;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

/**
 * Behaviour-preserving Java translation of AWS CardDemo CBACT04C (interest calculator).
 *
 * Deliberately keeps legacy semantics:
 *  - the last account in TCATBALF is never REWRITten (the PERFORM UNTIL loop exits
 *    before its ELSE branch can run);
 *  - interest is truncated toward zero, never rounded;
 *  - numeric results that do not fit the PIC lose their high-order digits;
 *  - TRAN-RECORD is a single working-storage area reused between writes, and the
 *    bytes the program never sets are written out as binary zeros.
 */
public final class Cbact04c {
    private static final Charset CS = StandardCharsets.ISO_8859_1;
    private static final int TCAT_LEN = 50, XREF_LEN = 50, DISC_LEN = 50, ACCT_LEN = 300, TRAN_LEN = 350;
    private static final BigDecimal TWELVE_HUNDRED = BigDecimal.valueOf(1200);
    private static final String POS = "{ABCDEFGHI", NEG = "}JKLMNOPQR";

    /** Equivalent of CALL 'CEE3ABD' (user abend). */
    static final class Abend extends RuntimeException {
        final int code;
        Abend(int code, String msg) { super(msg); this.code = code; }
    }

    // ----- datasets -----
    private final List<byte[]> tcatbal;
    private final Map<String, byte[]> xrefByAcct = new HashMap<>();
    private final Map<String, byte[]> discgrp = new HashMap<>();
    private final TreeMap<String, byte[]> accounts = new TreeMap<>();
    private final List<byte[]> transactions = new ArrayList<>();

    // ----- working storage -----
    private byte[] accountRecord = initialAccountRecord();
    private byte[] xrefRecord = new byte[XREF_LEN];
    private final byte[] tranRecord = initialTranRecord();
    private String lastAcctNum = "           ";
    private boolean firstTime = true;
    private BigDecimal totalInt = BigDecimal.ZERO.setScale(2);
    private int tranIdSuffix = 0;
    private final String parmDate;
    private final LocalDateTime now;

    private Cbact04c() throws IOException {
        tcatbal = read("TCATBALF", TCAT_LEN);
        for (byte[] r : read("XREFFILE", XREF_LEN)) xrefByAcct.put(str(r, 25, 11), r);
        for (byte[] r : read("DISCGRP", DISC_LEN)) discgrp.put(str(r, 0, 16), r);
        for (byte[] r : read("ACCTFILE", ACCT_LEN)) accounts.put(str(r, 0, 11), r);
        String parm = System.getenv().getOrDefault("PARITY_PARM", "");
        parmDate = (parm + " ".repeat(10)).substring(0, 10);
        String clock = System.getenv("PARITY_NOW");
        now = clock == null ? LocalDateTime.now() : LocalDateTime.parse(clock);
    }

    public static void main(String[] args) throws IOException {
        Cbact04c job = new Cbact04c();
        int exit = 0;
        try {
            job.run();
        } catch (Abend e) {
            System.out.println(e.getMessage());
            System.err.println("PARITY-ABEND U" + e.code);
            exit = 16;
        } finally {
            job.writeOutputs(); // files are closed (and flushed) even when the step abends
        }
        System.exit(exit);
    }

    private void run() {
        for (byte[] rec : tcatbal) {
            String acctId = str(rec, 0, 11);
            if (!acctId.equals(lastAcctNum)) {
                if (!firstTime) {
                    updateAccount();
                } else {
                    firstTime = false;
                }
                totalInt = BigDecimal.ZERO.setScale(2);
                lastAcctNum = acctId;
                byte[] acct = accounts.get(acctId);
                if (acct == null) throw new Abend(999, "ACCOUNT NOT FOUND: " + acctId);
                accountRecord = acct.clone();
                byte[] xref = xrefByAcct.get(acctId);
                if (xref == null) throw new Abend(999, "ACCOUNT NOT FOUND: " + acctId);
                xrefRecord = xref.clone();
            }
            String typeCd = str(rec, 11, 2);
            String catCd = str(rec, 13, 4);
            byte[] disc = discgrp.get(str(accountRecord, 112, 10) + typeCd + catCd);
            if (disc == null) {
                disc = discgrp.get("DEFAULT   " + typeCd + catCd);
                if (disc == null) throw new Abend(999, "ERROR READING DEFAULT DISCLOSURE GROUP");
            }
            BigDecimal rate = zoned(disc, 16, 6, 2);
            if (rate.signum() != 0) {
                BigDecimal bal = zoned(rec, 17, 11, 2);
                BigDecimal monthly = fit(bal.multiply(rate).divide(TWELVE_HUNDRED, 2, RoundingMode.DOWN), 9);
                totalInt = fit(totalInt.add(monthly), 9);
                writeTransaction(monthly);
            }
        }
        // Legacy quirk kept on purpose: CBACT04C exits its loop at end-of-file without
        // updating the last account, so no updateAccount() call here.
    }

    private void updateAccount() {
        BigDecimal bal = zoned(accountRecord, 12, 12, 2);
        putZoned(accountRecord, 12, 12, 2, fit(bal.add(totalInt), 10));
        putZoned(accountRecord, 78, 12, 2, BigDecimal.ZERO);
        putZoned(accountRecord, 90, 12, 2, BigDecimal.ZERO);
        String key = str(accountRecord, 0, 11);
        if (!accounts.containsKey(key)) throw new Abend(999, "ERROR RE-WRITING ACCOUNT FILE");
        accounts.put(key, accountRecord.clone());
    }

    private void writeTransaction(BigDecimal monthly) {
        tranIdSuffix = (tranIdSuffix + 1) % 1_000_000;
        put(tranRecord, 0, 16, parmDate + String.format("%06d", tranIdSuffix));
        put(tranRecord, 16, 2, "01");
        put(tranRecord, 18, 4, "0005");
        put(tranRecord, 22, 10, "System");
        // STRING ... INTO TRAN-DESC only overwrites the characters it produces.
        byte[] desc = ("Int. for a/c " + str(accountRecord, 0, 11)).getBytes(CS);
        System.arraycopy(desc, 0, tranRecord, 32, desc.length);
        putZoned(tranRecord, 132, 11, 2, monthly);
        put(tranRecord, 143, 9, "000000000");
        put(tranRecord, 152, 50, "");
        put(tranRecord, 202, 50, "");
        put(tranRecord, 252, 10, "");
        put(tranRecord, 262, 16, str(xrefRecord, 0, 16));
        String ts = String.format("%04d-%02d-%02d-%02d.%02d.%02d.%02d0000",
                now.getYear(), now.getMonthValue(), now.getDayOfMonth(),
                now.getHour(), now.getMinute(), now.getSecond(), now.getNano() / 10_000_000);
        put(tranRecord, 278, 26, ts);
        put(tranRecord, 304, 26, ts);
        transactions.add(tranRecord.clone());
    }

    private void writeOutputs() throws IOException {
        write("TRANSACT", transactions);
        write("ACCTFILE", new ArrayList<>(accounts.values()));
    }

    // ----- COBOL data helpers -----

    /** MOVE to a numeric field without ON SIZE ERROR: high-order digits are lost. */
    static BigDecimal fit(BigDecimal v, int intDigits) {
        BigInteger unscaled = v.unscaledValue();
        BigInteger mod = BigInteger.TEN.pow(intDigits + v.scale());
        BigInteger kept = unscaled.abs().mod(mod);
        return new BigDecimal(unscaled.signum() < 0 ? kept.negate() : kept, v.scale());
    }

    static BigDecimal zoned(byte[] rec, int off, int len, int scale) {
        String s = str(rec, off, len);
        char last = s.charAt(len - 1);
        boolean neg = NEG.indexOf(last) >= 0;
        int lastDigit = neg ? NEG.indexOf(last) : POS.indexOf(last);
        if (lastDigit < 0) lastDigit = Character.digit(last, 10);
        BigInteger digits = new BigInteger(s.substring(0, len - 1) + lastDigit);
        return new BigDecimal(neg ? digits.negate() : digits, scale);
    }

    static void putZoned(byte[] rec, int off, int len, int scale, BigDecimal v) {
        BigInteger unscaled = v.setScale(scale, RoundingMode.DOWN).unscaledValue();
        String digits = String.format("%0" + len + "d", unscaled.abs());
        digits = digits.substring(digits.length() - len);
        int lastDigit = digits.charAt(len - 1) - '0';
        char sign = unscaled.signum() < 0 ? NEG.charAt(lastDigit) : POS.charAt(lastDigit);
        put(rec, off, len, digits.substring(0, len - 1) + sign);
    }

    static void put(byte[] rec, int off, int len, String text) {
        byte[] b = (text.length() >= len ? text.substring(0, len) : text + " ".repeat(len - text.length())).getBytes(CS);
        System.arraycopy(b, 0, rec, off, len);
    }

    static String str(byte[] rec, int off, int len) {
        return new String(rec, off, len, CS);
    }

    private static byte[] initialAccountRecord() {
        byte[] r = new byte[ACCT_LEN];
        Arrays.fill(r, (byte) ' ');
        return r;
    }

    /**
     * TRAN-RECORD has no VALUE clauses, so its untouched bytes (the tail of TRAN-DESC and
     * the trailing FILLER) are whatever storage held: binary zeros under GnuCOBOL -std=ibm.
     * On z/OS this depends on compiler/runtime options (e.g. STORAGE), so the target
     * system must pin it down explicitly. Found by cobol-parity, not by reading the code.
     */
    private static byte[] initialTranRecord() {
        return new byte[TRAN_LEN];
    }

    private static List<byte[]> read(String dd, int len) throws IOException {
        byte[] raw = Files.readAllBytes(Path.of(System.getenv("DD_" + dd)));
        List<byte[]> out = new ArrayList<>();
        for (int i = 0; i + len <= raw.length; i += len) out.add(Arrays.copyOfRange(raw, i, i + len));
        return out;
    }

    private static void write(String dd, List<byte[]> recs) throws IOException {
        byte[] out = new byte[recs.size() * (recs.isEmpty() ? 0 : recs.get(0).length)];
        int pos = 0;
        for (byte[] r : recs) {
            System.arraycopy(r, 0, out, pos, r.length);
            pos += r.length;
        }
        Files.write(Path.of(System.getenv("DD_" + dd)), out);
    }
}
