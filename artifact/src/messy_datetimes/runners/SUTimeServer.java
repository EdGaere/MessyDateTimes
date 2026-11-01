import edu.stanford.nlp.ling.CoreAnnotations;
import edu.stanford.nlp.pipeline.*;
import edu.stanford.nlp.time.*;
import edu.stanford.nlp.util.CoreMap;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

/**
 * SUTimeServer: Stanford SUTime over the same line protocol as JavaTimeServer.
 *
 * SUTime emits TIMEX3, not ISO 8601. The mapping is applied only where it is
 * deterministic: a DATE or TIME whose value is a fully specified
 * yyyy-MM-dd[THH:mm[:ss]]. Anything underspecified -- 2024-W12, PRESENT_REF,
 * XXXX-03-15, a DURATION, a SET -- has no deterministic ISO 8601 reading and is
 * reported as UNMAPPABLE rather than counted as a wrong answer.
 *
 * SUTime was built for expressions embedded in text and anchored to a document
 * creation time. A benchmark instance is a bare column value with neither. Two
 * configurations are therefore run and reported separately:
 *   nodct    no document date supplied
 *   dct      document date fixed at 2026-01-01
 * Reporting only one would either understate SUTime or smuggle in an anchor a
 * data pipeline does not have.
 */
public class SUTimeServer {

    static final java.util.regex.Pattern FULL_DATE =
        java.util.regex.Pattern.compile("^(\\d{4})-(\\d{2})-(\\d{2})$");
    static final java.util.regex.Pattern FULL_DATETIME =
        java.util.regex.Pattern.compile("^(\\d{4})-(\\d{2})-(\\d{2})T(\\d{2}):(\\d{2})(?::(\\d{2}))?$");

    static String toIso(String timexValue) {
        if (timexValue == null) return null;
        var m = FULL_DATETIME.matcher(timexValue);
        if (m.matches()) {
            String sec = m.group(6) == null ? "00" : m.group(6);
            return m.group(1) + "-" + m.group(2) + "-" + m.group(3) + "T"
                 + m.group(4) + ":" + m.group(5) + ":" + sec;
        }
        m = FULL_DATE.matcher(timexValue);
        if (m.matches()) {
            return timexValue + "T00:00:00";
        }
        return null;   // underspecified: no deterministic ISO 8601 reading
    }

    public static void main(String[] args) throws IOException {
        String mode = args.length > 0 ? args[0] : "nodct";
        String dct = "2026-01-01";

        Properties props = new Properties();
        AnnotationPipeline pipeline = new AnnotationPipeline();
        pipeline.addAnnotator(new TokenizerAnnotator(false));
        pipeline.addAnnotator(new WordsToSentencesAnnotator(false));
        pipeline.addAnnotator(new POSTaggerAnnotator(false));
        pipeline.addAnnotator(new TimeAnnotator("sutime", props));

        BufferedReader in = new BufferedReader(
            new InputStreamReader(System.in, StandardCharsets.UTF_8));
        PrintWriter out = new PrintWriter(
            new OutputStreamWriter(System.out, StandardCharsets.UTF_8), true);

        System.err.println("SUTimeServer ready (" + mode + ")");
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
                Annotation annotation = new Annotation(s);
                if (mode.equals("dct")) {
                    annotation.set(CoreAnnotations.DocDateAnnotation.class, dct);
                }
                pipeline.annotate(annotation);
                List<CoreMap> timexes = annotation.get(TimeAnnotations.TimexAnnotations.class);
                if (timexes == null || timexes.isEmpty()) {
                    out.println("NULL"); continue;
                }
                String value = timexes.get(0).get(TimeExpression.Annotation.class)
                                      .getTemporal().getTimexValue();
                String iso = toIso(value);
                out.println(iso != null ? iso : "UNMAPPABLE:" + value);
            } catch (Exception e) {
                out.println("ERROR:" + e.getClass().getSimpleName());
            }
        }
    }
}
