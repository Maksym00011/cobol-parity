import java.math.BigDecimal;
import java.util.LinkedHashMap;
import java.util.Map;

public final class G03Good {
    public static Map<String, Object> execute(Map<String, Object> input) {
        BigDecimal a = (BigDecimal) input.get("IN-A");
        BigDecimal b = (BigDecimal) input.get("IN-B");
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("OUT-DIFF", a.subtract(b).abs());
        return out;
    }
}
