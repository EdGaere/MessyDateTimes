import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

/**
 * ParserRun: the JVM parser configurations, one value at a time, each timed (the run verb's JVM back end).
 *
 * The parse functions are ParserBench.make's, the timing harness's (timings/harness/ParserBench.java), which call the
 * paper's servers (JavaTimeServer, SUTimeServer, HeidelTimeServer, NattyServer) directly. Natty resolves a partial
 * value against the reference time given as the first argument; the others ignore it. A value with no answer
 * (NULL, UNMAPPABLE, an exception) is written as an empty answer.
 *
 *   java -cp <classes:jars> ParserRun <config> <now in ms since the epoch> < inputs.b64 > answers.tsv
 *   stdin  one base64(UTF-8 value) per line
 *   stdout one "base64(answer) TAB nanoseconds" per line, in order (base64 empty for no answer)
 *
 * configs: javatime-iso javatime-formats natty-null sutime-nodct sutime-dct heideltime-nodct
 * (heideltime-nodct needs -Dheideltime.config=<config.props> and the CoreNLP 3.9.2 classpath)
 *
 * -Dmessy.strict=true (the ambiguous verb): an exception is not a parse failure of these libraries (each signals one
 * with NULL, no match or no time expression), so it is a harness error: it is rethrown and the JVM exits non-zero.
 */
public class ParserRun {
    public static void main(String[] args) throws Exception {
        ParserBench.P p = ParserBench.make(args[0]);
        Date ref = new Date(Long.parseLong(args[1]));
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.US_ASCII));
        PrintWriter out = new PrintWriter(new OutputStreamWriter(System.out, StandardCharsets.US_ASCII), false);
        Base64.Decoder dec = Base64.getDecoder();
        Base64.Encoder enc = Base64.getEncoder();
        String line;
        while ((line = in.readLine()) != null) {
            if (line.isEmpty()) continue;
            String s = new String(dec.decode(line), StandardCharsets.UTF_8);
            long t0 = System.nanoTime();
            String r;
            if (ParserBench.STRICT) { r = p.parse(s, ref); }
            else { try { r = p.parse(s, ref); } catch (Exception e) { r = null; } }
            long ns = System.nanoTime() - t0;
            out.print(r == null ? "" : enc.encodeToString(r.getBytes(StandardCharsets.UTF_8)));
            out.print('\t');
            out.println(ns);
            out.flush();
        }
    }
}
