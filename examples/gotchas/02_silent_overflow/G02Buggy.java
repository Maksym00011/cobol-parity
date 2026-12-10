import java.math.BigDecimal;
import java.util.LinkedHashMap;
import java.util.Map;

public final class G02Buggy {
    public static Map<String, Object> execute(Map<String, Object> input) {
        BigDecimal a = (BigDecimal) input.get("IN-A");
        BigDecimal b = (BigDecimal) input.get("IN-B");
        BigDecimal sum = a.add(b);
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("OUT-SUM", sum);
        return out;
    }
}
