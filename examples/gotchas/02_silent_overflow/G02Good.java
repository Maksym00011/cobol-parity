import java.math.BigDecimal;
import java.util.LinkedHashMap;
import java.util.Map;

public final class G02Good {
    private static final BigDecimal MOD_10000 = new BigDecimal("10000");

    public static Map<String, Object> execute(Map<String, Object> input) {
        BigDecimal a = (BigDecimal) input.get("IN-A");
        BigDecimal b = (BigDecimal) input.get("IN-B");
        BigDecimal sum = a.add(b).remainder(MOD_10000);
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("OUT-SUM", sum);
        return out;
    }
}
