import com.joestelmach.natty.DateGroup;
import com.joestelmach.natty.Parser;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.*;

/**
 * NattyServer: Natty over the same line protocol as JavaTimeServer.
 *
 * Natty is a natural-language date parser built on a grammar rather than on
 * template enumeration, which makes it the closest Java analogue to
 * chrono-node. Like chrono-node it resolves relative expressions against the
 * current time, so an input it only partly understands can still yield a
 * confident, wrong answer rather than an abstention.
 */
public class NattyServer {

    public static void main(String[] args) throws IOException {
        Parser parser = new Parser();
        SimpleDateFormat iso = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.US);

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
                List<DateGroup> groups = parser.parse(s);
                if (groups.isEmpty() || groups.get(0).getDates().isEmpty()) {
                    out.println("NULL"); continue;
                }
                out.println(iso.format(groups.get(0).getDates().get(0)));
            } catch (Exception e) {
                out.println("ERROR:" + e.getClass().getSimpleName());
            }
        }
    }
}
