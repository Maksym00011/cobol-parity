import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.time.LocalDateTime;
import java.util.*;

/** Java translation of CBTRN02C (post daily transactions), GnuCOBOL -std=ibm -fsign=EBCDIC semantics. */
public class Cbtrn02cBlind {

    static final int DALY_LEN = 350, TRAN_LEN = 350, XREF_LEN = 50, REJ_LEN = 430, ACCT_LEN = 300, TCAT_LEN = 50;

    /** Indexed file kept in memory, written flat in key order on close. */
    static final class Idx {
        final String path; final int recLen, keyOff, keyLen;
        final TreeMap<String, byte[]> map = new TreeMap<>();
        boolean open;
        Idx(String path, int recLen, int keyOff, int keyLen) {
            this.path = path; this.recLen = recLen; this.keyOff = keyOff; this.keyLen = keyLen;
        }
        boolean load() {
            File f = new File(path);
            if (!f.isFile()) return false;
            try {
                byte[] all = Files.readAllBytes(f.toPath());
                for (int p = 0; p + recLen <= all.length; p += recLen) {
                    byte[] r = Arrays.copyOfRange(all, p, p + recLen);
                    map.putIfAbsent(key(r, keyOff, keyLen), r);
                }
                return true;
            } catch (IOException e) { return false; }
        }
        void save() {
            try (OutputStream os = new BufferedOutputStream(new FileOutputStream(path))) {
                for (byte[] r : map.values()) os.write(r);
            } catch (IOException e) { /* ignore */ }
        }
    }

    static String key(byte[] b, int off, int len) { return new String(b, off, len, StandardCharsets.ISO_8859_1); }

    static String dd(String name) {
        String v = System.getenv("DD_" + name);
        if (v == null || v.isEmpty()) v = System.getenv(name);
        return (v == null || v.isEmpty()) ? name : v;
    }

    // ---- files / state ----
    static InputStream dalytran; static boolean dalyOpen;
    static OutputStream dalyrejs; static boolean rejsOpen;
    static Idx tranFile, xrefFile, acctFile, tcatFile;

    static final byte[] cardXrefWs = spaces(XREF_LEN);
    static final byte[] accountWs = spaces(ACCT_LEN);
    static final byte[] tcatWs = spaces(TCAT_LEN);
    static final byte[] tranWs = spaces(TRAN_LEN);

    static byte[] spaces(int n) { byte[] b = new byte[n]; Arrays.fill(b, (byte) ' '); return b; }

    public static void main(String[] args) {
        // Initial WORKING-STORAGE values: numeric display fields are zero.
        Arrays.fill(cardXrefWs, 16, 36, (byte) '0');
        initAccountWs();
        Arrays.fill(tcatWs, 0, 11, (byte) '0'); Arrays.fill(tcatWs, 13, 28, (byte) '0');
        // GnuCOBOL initialises unnamed FILLER items without VALUE to binary zeros
        Arrays.fill(tcatWs, 28, 50, (byte) 0);
        Arrays.fill(cardXrefWs, 36, 50, (byte) 0);
        Arrays.fill(accountWs, 122, 300, (byte) 0);
        initTranWs();
        Arrays.fill(tranWs, 330, 350, (byte) 0);

        System.out.println("START OF EXECUTION OF PROGRAM CBTRN02C");
        // 0000 DALYTRAN open input
        try {
            File f = new File(dd("DALYTRAN"));
            if (!f.isFile()) throw new IOException();
            dalytran = new BufferedInputStream(new FileInputStream(f), 1 << 16);
            dalyOpen = true;
        } catch (IOException e) { System.out.println("ERROR OPENING DALYTRAN"); abend(); }
        // 0100 TRANFILE open output
        tranFile = new Idx(dd("TRANFILE"), TRAN_LEN, 0, 16);
        try { new FileOutputStream(tranFile.path).close(); tranFile.open = true; }
        catch (IOException e) { System.out.println("ERROR OPENING TRANSACTION FILE"); abend(); }
        // 0200 XREF open input
        xrefFile = new Idx(dd("XREFFILE"), XREF_LEN, 0, 16);
        if (!xrefFile.load()) { System.out.println("ERROR OPENING CROSS REF FILE"); abend(); }
        xrefFile.open = true;
        // 0300 DALYREJS open output
        try { dalyrejs = new BufferedOutputStream(new FileOutputStream(dd("DALYREJS")), 1 << 16); rejsOpen = true; }
        catch (IOException e) { System.out.println("ERROR OPENING DALY REJECTS FILE"); abend(); }
        // 0400 ACCTFILE open i-o
        acctFile = new Idx(dd("ACCTFILE"), ACCT_LEN, 0, 11);
        if (!acctFile.load()) { System.out.println("ERROR OPENING ACCOUNT MASTER FILE"); abend(); }
        acctFile.open = true;
        // 0500 TCATBALF open i-o
        tcatFile = new Idx(dd("TCATBALF"), TCAT_LEN, 0, 17);
        if (!tcatFile.load()) { System.out.println("ERROR OPENING TRANSACTION BALANCE FILE"); abend(); }
        tcatFile.open = true;

        long txCount = 0, rejCount = 0;
        while (true) {
            byte[] dt;
            try {
                dt = dalytran.readNBytes(DALY_LEN);
            } catch (IOException e) { dt = null; }
            if (dt == null) { System.out.println("ERROR READING DALYTRAN FILE"); abend(); return; }
            if (dt.length == 0) break;                      // status 10
            if (dt.length < DALY_LEN) {                      // short record -> status 04 -> abend
                System.out.println("ERROR READING DALYTRAN FILE"); abend(); return;
            }
            txCount++;
            int[] reason = {0};
            String[] desc = {""};
            validate(dt, reason, desc);
            if (reason[0] == 0) {
                post(dt);
            } else {
                rejCount++;
                writeReject(dt, reason[0], desc[0]);
            }
        }

        closeAll();
        System.out.println("TRANSACTIONS PROCESSED :" + String.format("%09d", txCount % 1000000000L));
        System.out.println("TRANSACTIONS REJECTED  :" + String.format("%09d", rejCount % 1000000000L));
        int rc = (rejCount % 1000000000L) > 0 ? 4 : 0;
        System.out.println("END OF EXECUTION OF PROGRAM CBTRN02C");
        System.out.flush();
        System.exit(rc);
    }

    static void initAccountWs() {
        Arrays.fill(accountWs, 0, 11, (byte) '0');
        Arrays.fill(accountWs, 12, 48, (byte) '0');
        Arrays.fill(accountWs, 78, 102, (byte) '0');
    }

    static void initTranWs() {
        Arrays.fill(tranWs, 18, 22, (byte) '0');
        Arrays.fill(tranWs, 132, 152, (byte) '0');
    }

    // ---- 1500-VALIDATE-TRAN ----
    static void validate(byte[] dt, int[] reason, String[] desc) {
        // 1500-A-LOOKUP-XREF
        byte[] x = xrefFile.map.get(key(dt, 262, 16));
        if (x == null) {
            reason[0] = 100; desc[0] = "INVALID CARD NUMBER FOUND";
            return;
        }
        System.arraycopy(x, 0, cardXrefWs, 0, XREF_LEN);
        // 1500-B-LOOKUP-ACCT
        byte[] a = acctFile.map.get(key(cardXrefWs, 25, 11));
        if (a == null) {
            reason[0] = 101; desc[0] = "ACCOUNT RECORD NOT FOUND";
            return;
        }
        System.arraycopy(a, 0, accountWs, 0, ACCT_LEN);
        long temp = decode(accountWs, 78, 12) - decode(accountWs, 90, 12) + decode(dt, 132, 11);
        byte[] tb = new byte[11];
        encode(temp, tb, 0, 11);                       // WS-TEMP-BAL S9(9)V99, high-order truncation
        long tempBal = decode(tb, 0, 11);
        if (!(decode(accountWs, 24, 12) >= tempBal)) {
            reason[0] = 102; desc[0] = "OVERLIMIT TRANSACTION";
        }
        if (!(cmpBytes(accountWs, 58, dt, 278, 10) >= 0)) {
            reason[0] = 103; desc[0] = "TRANSACTION RECEIVED AFTER ACCT EXPIRATION";
        }
    }

    static int cmpBytes(byte[] a, int ao, byte[] b, int bo, int len) {
        for (int i = 0; i < len; i++) {
            int x = a[ao + i] & 0xFF, y = b[bo + i] & 0xFF;
            if (x != y) return x < y ? -1 : 1;
        }
        return 0;
    }

    // ---- 2000-POST-TRANSACTION ----
    static void post(byte[] dt) {
        System.arraycopy(dt, 0, tranWs, 0, 304);           // TRAN-ID .. TRAN-ORIG-TS (raw moves)
        byte[] ts = db2Timestamp().getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(ts, 0, tranWs, 304, 26);
        updateTcatbal(dt);
        updateAccount(dt);
        writeTransaction();
    }

    static String db2Timestamp() {
        String now = System.getenv("PARITY_NOW");
        LocalDateTime t;
        try { t = (now == null || now.isEmpty()) ? LocalDateTime.now() : LocalDateTime.parse(now.trim()); }
        catch (Exception e) { t = LocalDateTime.now(); }
        int hundredths = t.getNano() / 10_000_000;
        return String.format("%04d-%02d-%02d-%02d.%02d.%02d.%02d0000",
                t.getYear(), t.getMonthValue(), t.getDayOfMonth(),
                t.getHour(), t.getMinute(), t.getSecond(), hundredths);
    }

    static void updateTcatbal(byte[] dt) {
        byte[] k = new byte[17];
        System.arraycopy(cardXrefWs, 25, k, 0, 11);
        System.arraycopy(dt, 16, k, 11, 2);
        System.arraycopy(dt, 18, k, 13, 4);
        String key = key(k, 0, 17);
        byte[] r = tcatFile.map.get(key);
        long amt = decode(dt, 132, 11);
        if (r == null) {
            // 2700-A: INITIALIZE (FILLER untouched), set key, ADD amount to zero balance
            System.arraycopy(k, 0, tcatWs, 0, 17);
            encode(0L + amt, tcatWs, 17, 11);
            String wkey = key(tcatWs, 0, 17);
            if (tcatFile.map.containsKey(wkey)) {
                System.out.println("ERROR WRITING TRANSACTION BALANCE FILE"); abend();
            }
            tcatFile.map.put(wkey, tcatWs.clone());
        } else {
            // 2700-B
            System.arraycopy(r, 0, tcatWs, 0, TCAT_LEN);
            encode(decode(tcatWs, 17, 11) + amt, tcatWs, 17, 11);
            String wkey = key(tcatWs, 0, 17);
            if (!tcatFile.map.containsKey(wkey)) {
                System.out.println("ERROR REWRITING TRANSACTION BALANCE FILE"); abend();
            }
            tcatFile.map.put(wkey, tcatWs.clone());
        }
    }

    static void updateAccount(byte[] dt) {
        long amt = decode(dt, 132, 11);
        encode(decode(accountWs, 12, 12) + amt, accountWs, 12, 12);
        if (amt >= 0) encode(decode(accountWs, 78, 12) + amt, accountWs, 78, 12);
        else encode(decode(accountWs, 90, 12) + amt, accountWs, 90, 12);
        String k = key(accountWs, 0, 11);
        if (acctFile.map.containsKey(k)) acctFile.map.put(k, accountWs.clone());
        // INVALID KEY -> reason 109 is set but never used
    }

    static void writeTransaction() {
        String k = key(tranWs, 0, 16);
        if (tranFile.map.containsKey(k)) {               // status 22 -> abend
            System.out.println("ERROR WRITING TO TRANSACTION FILE");
            System.out.println("FILE STATUS IS: NNNN0022");
            abend();
        }
        tranFile.map.put(k, tranWs.clone());
    }

    static void writeReject(byte[] dt, int reason, String desc) {
        byte[] rec = spaces(REJ_LEN);
        System.arraycopy(dt, 0, rec, 0, DALY_LEN);
        byte[] rs = String.format("%04d", reason).getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(rs, 0, rec, 350, 4);
        byte[] ds = desc.getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(ds, 0, rec, 354, Math.min(76, ds.length));
        try { dalyrejs.write(rec); }
        catch (IOException e) { System.out.println("ERROR WRITING TO REJECTS FILE"); abend(); }
    }

    // ---- numeric DISPLAY helpers (EBCDIC overpunch sign, trailing) ----
    static long pow10(int n) { long p = 1; for (int i = 0; i < n; i++) p *= 10; return p; }

    /** Decodes a signed zoned field as GnuCOBOL's decimal conversion does; result in units of the last digit. */
    static long decode(byte[] b, int off, int len) {
        int first = b[off] & 0xFF;
        if (first == 0xFF) return pow10(len);
        if (first == 0x00) return -pow10(len);
        long v = 0;
        for (int i = 0; i < len - 1; i++) v = v * 10 + (b[off + i] & 0x0F);
        int c = b[off + len - 1] & 0xFF;
        int d; boolean neg = false;
        if (c >= '0' && c <= '9') d = c - '0';
        else if (c == ' ') d = 0;
        else if (c == '{') d = 0;
        else if (c >= 'A' && c <= 'I') d = c - 'A' + 1;
        else if (c == '}') { d = 0; neg = true; }
        else if (c >= 'J' && c <= 'R') { d = c - 'J' + 1; neg = true; }
        else d = 0;
        v = v * 10 + d;
        return neg ? -v : v;
    }

    /** Stores value into a signed zoned field, truncating high-order digits; sign from the untruncated value. */
    static void encode(long v, byte[] b, int off, int len) {
        boolean neg = v < 0;
        long m = Math.abs(v) % pow10(len);
        for (int i = len - 1; i >= 0; i--) { b[off + i] = (byte) ('0' + (m % 10)); m /= 10; }
        int last = b[off + len - 1] - '0';
        b[off + len - 1] = (byte) (neg ? "}JKLMNOPQR".charAt(last) : "{ABCDEFGHI".charAt(last));
    }

    // ---- termination ----
    static void closeAll() {
        if (dalyOpen) { try { dalytran.close(); } catch (IOException ignored) { } dalyOpen = false; }
        if (tranFile != null && tranFile.open) { tranFile.save(); tranFile.open = false; }
        if (xrefFile != null) xrefFile.open = false;
        if (rejsOpen) { try { dalyrejs.close(); } catch (IOException ignored) { } rejsOpen = false; }
        if (acctFile != null && acctFile.open) { acctFile.save(); acctFile.open = false; }
        if (tcatFile != null && tcatFile.open) { tcatFile.save(); tcatFile.open = false; }
    }

    static void abend() {
        System.out.println("ABENDING PROGRAM");
        System.out.flush();
        closeAll();
        System.err.println("PARITY-ABEND U999");
        System.err.flush();
        System.exit(16);
    }
}
