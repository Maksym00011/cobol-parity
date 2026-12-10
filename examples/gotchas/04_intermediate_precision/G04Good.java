import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.LinkedHashMap;
import java.util.Map;

public final class G04Good {
    private static final BigDecimal TEN_THOUSAND = new BigDecimal("10000");
    private static final BigDecimal HUNDRED = new BigDecimal("100");

    public static Map<String, Object> execute(Map<String, Object> input) {
        BigDecimal amt = (BigDecimal) input.get("IN-AMT");
        BigDecimal bps = (BigDecimal) input.get("IN-BPS");
        BigDecimal disc = (BigDecimal) input.get("IN-DISC-PCT");

        BigDecimal step1 = amt.multiply(bps).divide(TEN_THOUSAND, 2, RoundingMode.DOWN);
        BigDecimal step2 = step1.multiply(disc).divide(HUNDRED, 2, RoundingMode.DOWN);

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("OUT-FINAL", step2);
        return out;
    }
}
