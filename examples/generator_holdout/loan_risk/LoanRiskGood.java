import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.LinkedHashMap;
import java.util.Map;

public final class LoanRiskGood {
    private static final BigDecimal AMT_HIGH = new BigDecimal("25000.00");
    private static final BigDecimal DTI_HIGH = new BigDecimal("43.50");

    public static Map<String, Object> execute(Map<String, Object> input) {
        String product = ((String) input.get("REQ-PRODUCT")).stripTrailing();
        int score = ((BigDecimal) input.get("REQ-SCORE")).intValue();
        BigDecimal amount = (BigDecimal) input.get("REQ-AMOUNT");
        BigDecimal dti = (BigDecimal) input.get("REQ-DTI");
        int term = ((BigDecimal) input.get("REQ-TERM")).intValue();

        Map<String, Object> out = new LinkedHashMap<>();
        if (amount.compareTo(BigDecimal.ZERO) <= 0) {
            out.put("RES-TIER", "RJ");
            out.put("RES-APR", new BigDecimal("0.00"));
            return out;
        }

        String tier;
        BigDecimal apr;
        if (score >= 780) {
            tier = "A1";
            apr = new BigDecimal("4.50");
        } else if (score >= 700) {
            tier = "B1";
            apr = new BigDecimal("6.25");
        } else if (score >= 620) {
            tier = "C1";
            apr = new BigDecimal("9.75");
        } else {
            tier = "D1";
            apr = new BigDecimal("14.50");
        }

        switch (product) {
            case "MORT" -> apr = apr.add(term == 360 ? new BigDecimal("0.50") : new BigDecimal("-0.25"));
            case "AUTO" -> apr = apr.subtract(new BigDecimal("0.50"));
            case "PERS" -> apr = apr.add(new BigDecimal("1.25"));
            default -> apr = apr.add(new BigDecimal("2.00"));
        }

        if (amount.compareTo(AMT_HIGH) > 0) {
            apr = apr.add(dti.compareTo(DTI_HIGH) > 0 ? new BigDecimal("1.50") : new BigDecimal("0.25"));
        }

        out.put("RES-TIER", tier);
        out.put("RES-APR", apr.setScale(2, RoundingMode.DOWN));
        return out;
    }
}
