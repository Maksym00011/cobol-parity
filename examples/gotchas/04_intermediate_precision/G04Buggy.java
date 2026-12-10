import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.LinkedHashMap;
import java.util.Map;

public final class G04Buggy {
    private static final BigDecimal ONE_MILLION = new BigDecimal("1000000");

    public static Map<String, Object> execute(Map<String, Object> input) {
        BigDecimal amt = (BigDecimal) input.get("IN-AMT");
        BigDecimal bps = (BigDecimal) input.get("IN-BPS");
        BigDecimal disc = (BigDecimal) input.get("IN-DISC-PCT");

        // Fused expression loses intermediate truncation at WS-STEP1.
        BigDecimal combined = amt.multiply(bps).multiply(disc)
            .divide(ONE_MILLION, 2, RoundingMode.DOWN);

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("OUT-FINAL", combined);
        return out;
    }
}
