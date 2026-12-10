import java.nio.charset.Charset;
import java.util.LinkedHashMap;
import java.util.Map;

public final class G05Good {
    private static final Charset EBCDIC = Charset.forName("Cp1047");

    public static Map<String, Object> execute(Map<String, Object> input) {
        byte[] left = ((String) input.get("IN-LEFT")).getBytes(EBCDIC);
        byte[] right = ((String) input.get("IN-RIGHT")).getBytes(EBCDIC);
        int cmp = 0;
        int len = Math.min(left.length, right.length);
        for (int i = 0; i < len; i++) {
            int a = left[i] & 0xFF;
            int b = right[i] & 0xFF;
            if (a != b) {
                cmp = Integer.compare(a, b);
                break;
            }
        }
        String code = cmp < 0 ? "LT" : (cmp > 0 ? "GT" : "EQ");
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("OUT-CMP", code);
        return out;
    }
}
