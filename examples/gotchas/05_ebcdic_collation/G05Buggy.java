import java.util.LinkedHashMap;
import java.util.Map;

public final class G05Buggy {
    public static Map<String, Object> execute(Map<String, Object> input) {
        String left = (String) input.get("IN-LEFT");
        String right = (String) input.get("IN-RIGHT");
        // ASCII compareTo: '0' < 'A' < 'a', opposite of EBCDIC ('a' < 'A' < '0').
        int cmp = left.compareTo(right);
        String code = cmp < 0 ? "LT" : (cmp > 0 ? "GT" : "EQ");
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("OUT-CMP", code);
        return out;
    }
}
