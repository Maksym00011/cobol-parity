import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.LinkedHashMap;
import java.util.Map;

public final class G01Buggy {
    private static final BigDecimal HUNDRED = new BigDecimal("100");

    public static Map<String, Object> execute(Map<String, Object> input) {
        BigDecimal amt = (BigDecimal) input.get("IN-AMT");
        BigDecimal pct = (BigDecimal) input.get("IN-PCT");
        BigDecimal res = amt.multiply(pct).divide(HUNDRED, 2, RoundingMode.HALF_UP);
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("OUT-RES", res);
        return out;
    }
}
