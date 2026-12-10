import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

public final class CardIntBuggy {
    private static final int REC_LEN = 38;
    private static final BigDecimal TWELVE_HUNDRED = new BigDecimal("1200");

    public static void main(String[] args) throws IOException {
        byte[] raw = Files.readAllBytes(Path.of(System.getenv("DD_INTIN")));
        int count = raw.length / REC_LEN;
        byte[] out = new byte[count * REC_LEN];

        for (int i = 0; i < count; i++) {
            String rec = new String(raw, i * REC_LEN, REC_LEN, StandardCharsets.US_ASCII);
            String acctId = rec.substring(0, 11);
            BigDecimal bal = decodeSigned(rec.substring(21, 32), 2);
            BigDecimal rate = decodeSigned(rec.substring(32, 38), 2);

            BigDecimal monthlyInt = BigDecimal.ZERO.setScale(2);
            BigDecimal newBal = bal;
            String applied = "N";
            if (bal.compareTo(BigDecimal.ZERO) > 0 && rate.compareTo(BigDecimal.ZERO) != 0) {
                // Typical LLM migration error: HALF_UP instead of COBOL truncation (DOWN).
                monthlyInt = bal.multiply(rate).divide(TWELVE_HUNDRED, 2, RoundingMode.HALF_UP);
                newBal = bal.add(monthlyInt);
                applied = "Y";
            }

            String outRec = acctId
                + encodeSigned(monthlyInt, 11, 2)
                + encodeSigned(newBal, 11, 2)
                + applied;
            byte[] outBytes = outRec.getBytes(StandardCharsets.US_ASCII);
            System.arraycopy(outBytes, 0, out, i * REC_LEN, REC_LEN);
        }

        Files.write(Path.of(System.getenv("DD_INTOUT")), out);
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
