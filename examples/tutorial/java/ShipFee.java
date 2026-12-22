import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.Map;

/** SHIPFEE after fixing the three findings in the report on ShipFeeFirst. */
public class ShipFee {
    record Customer(char type, BigDecimal rate) {}

    public static void main(String[] args) throws IOException {
        Map<String, Customer> customers = new HashMap<>();
        String custFile = read("CUSTFILE");
        for (int i = 0; i < custFile.length(); i += 20) {
            String rec = custFile.substring(i, i + 20);
            customers.put(rec.substring(0, 5), new Customer(rec.charAt(5), decimal(rec.substring(6, 11), 2)));
        }

        int returnCode = 0;
        ByteArrayOutputStream invoices = new ByteArrayOutputStream();
        String orders = read("ORDERS");
        for (int i = 0; i < orders.length(); i += 20) {
            String rec = orders.substring(i, i + 20);
            String custId = rec.substring(8, 13);
            Customer customer = customers.get(custId);
            if (customer == null) {
                returnCode = 4;
                continue;
            }
            BigDecimal fee = decimal(rec.substring(13, 18), 1).multiply(customer.rate());
            fee = store(fee);
            if (customer.type() == 'G') {
                fee = store(fee.multiply(new BigDecimal("0.9")));
            }
            String line = rec.substring(0, 8) + custId + signed(fee, 7);
            invoices.write(line.getBytes(StandardCharsets.ISO_8859_1));
        }
        Files.write(path("INVOICES"), invoices.toByteArray());
        System.exit(returnCode);
    }

    /** COMPUTE into PIC S9(5)V99 without ROUNDED or SIZE ERROR: drops extra digits at both ends. */
    static BigDecimal store(BigDecimal value) {
        return value.setScale(2, RoundingMode.DOWN).remainder(new BigDecimal("100000"));
    }

    static Path path(String dd) {
        return Path.of(System.getenv("DD_" + dd));
    }

    static String read(String dd) throws IOException {
        return Files.readString(path(dd), StandardCharsets.ISO_8859_1);
    }

    static BigDecimal decimal(String digits, int scale) {
        return new BigDecimal(digits).movePointLeft(scale);
    }

    /** PIC S9 DISPLAY: the last digit carries the sign ("{" = +0, "A" = +1 ... "I" = +9). */
    static String signed(BigDecimal value, int length) {
        String digits = String.format("%0" + length + "d", value.unscaledValue());
        int last = digits.charAt(digits.length() - 1) - '0';
        return digits.substring(0, digits.length() - 1) + "{ABCDEFGHI".charAt(last);
    }
}
