import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.LinkedHashMap;
import java.util.Map;

public final class G06Buggy {
    private static final BigDecimal TWELVE_HUNDRED = new BigDecimal("1200");

    public static Map<String, Object> execute(Map<String, Object> input) {
        BigDecimal acct = (BigDecimal) input.get("IN-ACCT");
        BigDecimal bal = (BigDecimal) input.get("IN-BAL");
        BigDecimal rate = (BigDecimal) input.get("IN-RATE");

        BigDecimal interest = BigDecimal.ZERO.setScale(2);
        if (bal.compareTo(BigDecimal.ZERO) > 0) {
            interest = bal.multiply(rate).divide(TWELVE_HUNDRED, 2, RoundingMode.HALF_UP);
        }

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("OUT-ACCT", acct);
        out.put("OUT-INT", interest);
        return out;
    }
}
