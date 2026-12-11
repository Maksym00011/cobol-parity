import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.LinkedHashMap;
import java.util.Map;

public final class TaxBrkGood {
    private static final BigDecimal HUNDRED = new BigDecimal("100");
    private static final BigDecimal B1 = new BigDecimal("2500.00");
    private static final BigDecimal B2 = new BigDecimal("12500.00");
    private static final BigDecimal B3 = new BigDecimal("50000.00");

    public static Map<String, Object> execute(Map<String, Object> input) {
        String region = ((String) input.get("REQ-REGION")).stripTrailing();
        String status = ((String) input.get("REQ-STATUS")).stripTrailing();
        BigDecimal income = (BigDecimal) input.get("REQ-INCOME");
        BigDecimal surcharge = (BigDecimal) input.get("REQ-SURCHARGE");

        Map<String, Object> out = new LinkedHashMap<>();
        if (income.compareTo(BigDecimal.ZERO) <= 0) {
            out.put("RES-TAX", new BigDecimal("0.00"));
            out.put("RES-CODE", "ER");
            return out;
        }
        if ("EX".equals(status)) {
            out.put("RES-TAX", new BigDecimal("0.00"));
            out.put("RES-CODE", "EX");
            return out;
        }

        int rate = switch (region) {
            case "NORTH" -> 10;
            case "SOUTH" -> 12;
            case "EAST" -> 14;
            case "WEST" -> 16;
            case "INTL" -> 20;
            default -> 18;
        };

        if (income.compareTo(B1) > 0) {
            rate += 5;
            if (income.compareTo(B2) > 0) {
                rate += 5;
                if (income.compareTo(B3) >= 0) {
                    rate += 5;
                }
            }
        }

        BigDecimal effRate = BigDecimal.valueOf(rate).add(surcharge);
        BigDecimal tax = income.multiply(effRate).divide(HUNDRED, 2, RoundingMode.DOWN);
        out.put("RES-TAX", tax);
        out.put("RES-CODE", "OK");
        return out;
    }
}
