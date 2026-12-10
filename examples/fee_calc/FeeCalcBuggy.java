import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.LinkedHashMap;
import java.util.Map;

public final class FeeCalcBuggy {
    private static final BigDecimal TEN_THOUSAND = new BigDecimal("10000");
    private static final BigDecimal GOLD_DISCOUNT = new BigDecimal("0.75");

    private FeeCalcBuggy() {}

    public static Map<String, Object> execute(Map<String, Object> input) {
        BigDecimal amount = (BigDecimal) input.get("REQ-AMOUNT");
        BigDecimal rateBps = (BigDecimal) input.get("REQ-RATE-BPS");
        String tier = ((String) input.get("REQ-TIER")).trim();
        BigDecimal minFee = (BigDecimal) input.get("REQ-MIN-FEE");
        BigDecimal maxFee = (BigDecimal) input.get("REQ-MAX-FEE");

        Map<String, Object> output = new LinkedHashMap<>();
        if (amount.compareTo(BigDecimal.ZERO) <= 0) {
            output.put("RES-FEE", new BigDecimal("0.00"));
            output.put("RES-NET-AMOUNT", new BigDecimal("0.00"));
            output.put("RES-STATUS", "ER");
            return output;
        }

        // Typical translation bug: HALF_UP instead of COBOL truncation (DOWN).
        BigDecimal rawFee = amount.multiply(rateBps).divide(TEN_THOUSAND, 2, RoundingMode.HALF_UP);

        if ("GOLD".equals(tier)) {
            rawFee = rawFee.multiply(GOLD_DISCOUNT).setScale(2, RoundingMode.HALF_UP);
        }

        if (rawFee.compareTo(minFee) < 0) {
            rawFee = minFee;
        }

        if (maxFee.compareTo(BigDecimal.ZERO) > 0 && rawFee.compareTo(maxFee) > 0) {
            rawFee = maxFee;
        }

        BigDecimal resFee = rawFee.setScale(2, RoundingMode.HALF_UP);
        BigDecimal netAmount = amount.subtract(resFee).setScale(2, RoundingMode.HALF_UP);

        output.put("RES-FEE", resFee);
        output.put("RES-NET-AMOUNT", netAmount);
        output.put("RES-STATUS", "OK");
        return output;
    }
}
