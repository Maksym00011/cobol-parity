import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

public final class CardAcctBuggy {
    private static final int IN_LEN = 300;
    private static final BigDecimal HUNDRED = new BigDecimal("100");
    private static final BigDecimal MAX_UTIL = new BigDecimal("999.99");

    public static void main(String[] args) throws IOException {
        byte[] raw = Files.readAllBytes(Path.of(System.getenv("DD_ACCTIN")));
        int count = raw.length / IN_LEN;
        byte[] out = new byte[count * 33];

        for (int i = 0; i < count; i++) {
            String rec = new String(raw, i * IN_LEN, IN_LEN, StandardCharsets.US_ASCII);
            String acctId = rec.substring(0, 11);
            String status = rec.substring(11, 12);
            BigDecimal currBal = decodeSigned(rec.substring(12, 24), 2);
            BigDecimal creditLimit = decodeSigned(rec.substring(24, 36), 2);

            BigDecimal avail = creditLimit.subtract(currBal);
            // Bug 1: >= instead of > for over-limit check
            String overLimit = currBal.compareTo(creditLimit) >= 0 ? "Y" : "N";
            BigDecimal util = BigDecimal.ZERO.setScale(2);
            if (creditLimit.compareTo(BigDecimal.ZERO) > 0 && currBal.compareTo(BigDecimal.ZERO) > 0) {
                if (currBal.compareTo(creditLimit) > 0) {
                    util = MAX_UTIL;
                } else {
                    // Bug 2: HALF_UP instead of COBOL truncation (DOWN)
                    util = currBal.multiply(HUNDRED).divide(creditLimit, 2, RoundingMode.HALF_UP);
                }
            }

            String outRec = acctId
                + status
                + encodeSigned(avail, 11, 2)
                + encodeSigned(util, 5, 2)
                + overLimit;
            byte[] outBytes = outRec.getBytes(StandardCharsets.US_ASCII);
            System.arraycopy(outBytes, 0, out, i * 33, 33);
        }

        Files.write(Path.of(System.getenv("DD_ACCTOUT")), out);
    }

    private static BigDecimal decodeSigned(String s, int scale) {
        char last = s.charAt(s.length() - 1);
        boolean neg = last >= 'p' && last <= 'y';
        char fixedLast = neg ? (char) ('0' + (last - 'p')) : last;
        String digits = s.substring(0, s.length() - 1) + fixedLast;
        BigDecimal mag = new BigDecimal(digits).movePointLeft(scale);
        return neg ? mag.negate() : mag;
    }

    private static String encodeSigned(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.HALF_UP);
        boolean neg = scaled.signum() < 0;
        String digits = scaled.abs().movePointRight(scale).toBigIntegerExact().toString();
        int total = intDigits + scale;
        String padded = "0".repeat(Math.max(0, total - digits.length())) + digits;
        if (!neg) {
            return padded;
        }
        char last = (char) ('p' + (padded.charAt(padded.length() - 1) - '0'));
        return padded.substring(0, padded.length() - 1) + last;
    }
}
