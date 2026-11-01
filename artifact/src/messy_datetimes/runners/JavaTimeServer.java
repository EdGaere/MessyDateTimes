import java.io.*;
import java.nio.charset.StandardCharsets;
import java.time.*;
import java.time.format.*;
import java.util.*;

/**
 * JavaTimeServer: java.time parsing over a line protocol.
 *
 * One JVM is started per evaluation and kept alive; the caller writes one
 * base64-encoded input per line and reads one result per line. Base64 avoids
 * any newline or encoding ambiguity in the wire format. Results are the ISO
 * 8601 datetime, "NULL" if the parser declined, or "ERROR:<type>" if it threw,
 * so exceptions and nulls can be reported separately.
 *
 * Modes:
 *   iso      LocalDateTime.parse / LocalDate.parse -- the JDK out of the box,
 *            which accepts ISO 8601 and nothing else.
 *   formats  an explicit list of DateTimeFormatter patterns, the Java
 *            counterpart to DuckDB try_strptime. Not out of the box.
 */
public class JavaTimeServer {

    // Mirrors the 25 formats given to DuckDB try_strptime, in Java pattern syntax.
    private static final String[] PATTERNS = {
        "yyyy-MM-dd'T'HH:mm:ss", "yyyy-MM-dd HH:mm:ss", "yyyy-MM-dd HH:mm", "yyyy-MM-dd",
        "d MMMM yyyy HH:mm:ss", "d MMMM yyyy HH:mm", "d MMMM yyyy",
        "d MMM yyyy HH:mm:ss", "d MMM yyyy HH:mm", "d MMM yyyy",
        "MMMM d yyyy HH:mm:ss", "MMMM d yyyy HH:mm", "MMMM d yyyy",
        "MMM d yyyy HH:mm:ss", "MMM d yyyy HH:mm", "MMM d yyyy",
        "d-MMMM-yyyy HH:mm:ss", "d-MMM-yyyy HH:mm:ss",
        "MMMM-d-yyyy HH:mm:ss", "MMM-d-yyyy HH:mm:ss",
        "d/MMMM/yyyy HH:mm:ss", "d/MMM/yyyy HH:mm:ss",
        "MMMM/d/yyyy HH:mm:ss", "MMM/d/yyyy HH:mm:ss",
        "yyyy MMMM d HH:mm:ss",
    };

    /** Output formatter. LocalDateTime.toString() omits zero seconds, which would
     *  not match a gold label of the form yyyy-MM-ddTHH:mm:ss, so the seconds are
     *  always written explicitly. */
    private static final DateTimeFormatter OUT =
        DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss", Locale.US);

    private static final List<DateTimeFormatter> FORMATTERS = new ArrayList<>();
    static {
        for (String p : PATTERNS) {
            FORMATTERS.add(DateTimeFormatter.ofPattern(p, Locale.US));
        }
    }

    static String parseIso(String s) {
        try {
            return LocalDateTime.parse(s).format(OUT);
        } catch (DateTimeParseException e) {
            try {
                return LocalDate.parse(s).atStartOfDay().format(OUT);
            } catch (DateTimeParseException e2) {
                return "NULL";
            }
        }
    }

    static String parseFormats(String s) {
        for (DateTimeFormatter f : FORMATTERS) {
            try {
                return LocalDateTime.parse(s, f).format(OUT);
            } catch (DateTimeParseException ignored) { }
            try {
                return LocalDate.parse(s, f).atStartOfDay().format(OUT);
            } catch (DateTimeParseException ignored) { }
        }
        return "NULL";
    }

    public static void main(String[] args) throws IOException {
        String mode = args.length > 0 ? args[0] : "iso";
        BufferedReader in = new BufferedReader(
            new InputStreamReader(System.in, StandardCharsets.UTF_8));
        PrintWriter out = new PrintWriter(
            new OutputStreamWriter(System.out, StandardCharsets.UTF_8), true);
        String line;
        while ((line = in.readLine()) != null) {
            if (line.isEmpty()) continue;
            String s;
            try {
                s = new String(Base64.getDecoder().decode(line), StandardCharsets.UTF_8);
            } catch (IllegalArgumentException e) {
                out.println("ERROR:Base64"); continue;
            }
            try {
                out.println(mode.equals("formats") ? parseFormats(s) : parseIso(s));
            } catch (Exception e) {
                out.println("ERROR:" + e.getClass().getSimpleName());
            }
        }
    }
}
