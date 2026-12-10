import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.Charset;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

/**
 * "Clean code" translation of CBACT04C in the style modernization projects usually
 * produce: domain objects, a grouped loop, BigDecimal with HALF_UP rounding, fail-fast
 * exceptions. It reads naturally and passes a reviewer's eye; cobol-parity shows where
 * it stops behaving like the mainframe program.
 */
public final class Cbact04cIdiomatic {
    private static final Charset CS = StandardCharsets.ISO_8859_1;
    private static final String POS = "{ABCDEFGHI", NEG = "}JKLMNOPQR";
    private static final DateTimeFormatter DB2_TS = DateTimeFormatter.ofPattern("yyyy-MM-dd-HH.mm.ss.SSSSSS");

    record CategoryBalance(String acctId, String typeCd, String catCd, BigDecimal balance) {}

    public static void main(String[] args) throws IOException {
        String runDate = System.getenv().getOrDefault("PARITY_PARM", "");
        String clock = System.getenv("PARITY_NOW");
        LocalDateTime now = clock == null ? LocalDateTime.now() : LocalDateTime.parse(clock);

        List<CategoryBalance> balances = new ArrayList<>();
        for (byte[] r : read("TCATBALF", 50)) {
            balances.add(new CategoryBalance(s(r, 0, 11), s(r, 11, 2), s(r, 13, 4), zoned(s(r, 17, 11), 2)));
        }
        Map<String, String> cardByAccount = new LinkedHashMap<>();
        for (byte[] r : read("XREFFILE", 50)) cardByAccount.put(s(r, 25, 11), s(r, 0, 16));
        Map<String, BigDecimal> rates = new LinkedHashMap<>();
        for (byte[] r : read("DISCGRP", 50)) rates.put(s(r, 0, 16), zoned(s(r, 16, 6), 2));
        TreeMap<String, byte[]> accounts = new TreeMap<>();
        for (byte[] r : read("ACCTFILE", 300)) accounts.put(s(r, 0, 11), r);

        Map<String, List<CategoryBalance>> byAccount = new LinkedHashMap<>();
        for (CategoryBalance b : balances) byAccount.computeIfAbsent(b.acctId(), k -> new ArrayList<>()).add(b);

        List<byte[]> transactions = new ArrayList<>();
        int seq = 0;
        for (Map.Entry<String, List<CategoryBalance>> e : byAccount.entrySet()) {
            byte[] account = accounts.get(e.getKey());
            if (account == null) throw new IllegalStateException("Account not found: " + e.getKey());
            String card = cardByAccount.get(e.getKey());
            if (card == null) throw new IllegalStateException("No card for account " + e.getKey());
            String group = s(account, 112, 10);

            BigDecimal totalInterest = BigDecimal.ZERO;
            for (CategoryBalance b : e.getValue()) {
                BigDecimal rate = rates.get(group + b.typeCd() + b.catCd());
                if (rate == null) rate = rates.get("DEFAULT   " + b.typeCd() + b.catCd());
                if (rate == null) throw new IllegalStateException("No default rate for " + b);
                if (rate.signum() == 0) continue;

                BigDecimal interest = b.balance().multiply(rate)
                        .divide(BigDecimal.valueOf(1200), 2, RoundingMode.HALF_UP);
                totalInterest = totalInterest.add(interest);

                seq++;
                StringBuilder t = new StringBuilder();
                t.append(pad(runDate, 10)).append(String.format("%06d", seq));
                t.append("01").append("0005").append(pad("System", 10));
                t.append(pad("Int. for a/c " + e.getKey(), 100));
                t.append(zonedText(interest, 11));
                t.append("000000000").append(pad("", 50)).append(pad("", 50)).append(pad("", 10));
                t.append(pad(card, 16));
                t.append(now.format(DB2_TS)).append(now.format(DB2_TS));
                t.append(pad("", 20));
                transactions.add(t.toString().getBytes(CS));
            }

            BigDecimal newBalance = zoned(s(account, 12, 12), 2).add(totalInterest);
            byte[] updated = account.clone();
            put(updated, 12, zonedText(newBalance, 12));
            put(updated, 78, zonedText(BigDecimal.ZERO, 12));
            put(updated, 90, zonedText(BigDecimal.ZERO, 12));
            accounts.put(e.getKey(), updated);
        }

        write("TRANSACT", transactions);
        write("ACCTFILE", new ArrayList<>(accounts.values()));
    }

    static BigDecimal zoned(String text, int scale) {
        char last = text.charAt(text.length() - 1);
        boolean negative = NEG.indexOf(last) >= 0;
        int digit = negative ? NEG.indexOf(last) : POS.indexOf(last);
        BigDecimal v = new BigDecimal(text.substring(0, text.length() - 1) + digit).movePointLeft(scale);
        return negative ? v.negate() : v;
    }

    static String zonedText(BigDecimal v, int len) {
        String digits = v.setScale(2, RoundingMode.HALF_UP).unscaledValue().abs().toString();
        if (digits.length() > len) throw new ArithmeticException("Value " + v + " does not fit " + len + " digits");
        digits = "0".repeat(len - digits.length()) + digits;
        int last = digits.charAt(len - 1) - '0';
        return digits.substring(0, len - 1) + (v.signum() < 0 ? NEG.charAt(last) : POS.charAt(last));
    }

    static String pad(String text, int len) {
        return text.length() >= len ? text.substring(0, len) : text + " ".repeat(len - text.length());
    }

    static String s(byte[] r, int off, int len) {
        return new String(r, off, len, CS);
    }

    static void put(byte[] r, int off, String text) {
        byte[] b = text.getBytes(CS);
        System.arraycopy(b, 0, r, off, b.length);
    }

    static List<byte[]> read(String dd, int len) throws IOException {
        byte[] raw = Files.readAllBytes(Path.of(System.getenv("DD_" + dd)));
        List<byte[]> out = new ArrayList<>();
        for (int i = 0; i + len <= raw.length; i += len) {
            byte[] r = new byte[len];
            System.arraycopy(raw, i, r, 0, len);
            out.add(r);
        }
        return out;
    }

    static void write(String dd, List<byte[]> recs) throws IOException {
        java.io.ByteArrayOutputStream out = new java.io.ByteArrayOutputStream();
        for (byte[] r : recs) out.write(r);
        Files.write(Path.of(System.getenv("DD_" + dd)), out.toByteArray());
    }
}
