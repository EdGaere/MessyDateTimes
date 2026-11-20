// RecheckJvm.java (2026-11-19, claude): the JVM configurations called directly, as the registry documents them, for
// test_ambiguous_recheck.py; independent of runners/ParserRun.java and the *Server.java runners.
//   java RecheckJvm main <file>   javatime-iso, javatime-formats, natty-null, sutime-nodct, sutime-dct (lib/*)
// (heideltime-nodct: RecheckHeidel.java, on its own classpath.) Reads lines "config<TAB>base64(value)" from <file>; writes one line per input: the answer, "" for no
// answer, or "EXC:<class>: <message>" when the library raised. Run with -Duser.timezone=Europe/Zurich.
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class RecheckJvm {
    static final String[] FORMATS = {"yyyy-MM-dd'T'HH:mm:ss", "yyyy-MM-dd HH:mm:ss", "yyyy-MM-dd HH:mm", "yyyy-MM-dd",
        "d MMMM yyyy HH:mm:ss", "d MMMM yyyy HH:mm", "d MMMM yyyy", "d MMM yyyy HH:mm:ss", "d MMM yyyy HH:mm", "d MMM yyyy",
        "MMMM d yyyy HH:mm:ss", "MMMM d yyyy HH:mm", "MMMM d yyyy", "MMM d yyyy HH:mm:ss", "MMM d yyyy HH:mm", "MMM d yyyy",
        "d-MMMM-yyyy HH:mm:ss", "d-MMM-yyyy HH:mm:ss", "MMMM-d-yyyy HH:mm:ss", "MMM-d-yyyy HH:mm:ss", "d/MMMM/yyyy HH:mm:ss",
        "d/MMM/yyyy HH:mm:ss", "MMMM/d/yyyy HH:mm:ss", "MMM/d/yyyy HH:mm:ss", "yyyy MMMM d HH:mm:ss"};
    // a TIMEX3 value is an answer only when it is a full date, with or without a time (the registry's mapping)
    static final Pattern FULL = Pattern.compile("^\\d{4}-\\d{2}-\\d{2}(T\\d{2}:\\d{2}(:\\d{2})?)?$");
    static final Pattern TIMEX = Pattern.compile("<TIMEX3[^>]*\\bvalue=\"([^\"]*)\"");

    static String full(String v) { return v != null && FULL.matcher(v).matches() ? v : ""; }

    static String javatime(String s, boolean formats) {
        if (!formats) {
            try { return LocalDateTime.parse(s).toString(); } catch (DateTimeParseException e) { }
            try { return LocalDate.parse(s).atStartOfDay().toString(); } catch (DateTimeParseException e) { }
            return "";
        }
        for (String p : FORMATS) {
            DateTimeFormatter f = DateTimeFormatter.ofPattern(p, Locale.US);
            try { return LocalDateTime.parse(s, f).toString(); } catch (DateTimeParseException e) { }
            try { return LocalDate.parse(s, f).atStartOfDay().toString(); } catch (DateTimeParseException e) { }
        }
        return "";
    }

    public static void main(String[] args) throws Exception {
        List<String> lines = Files.readAllLines(Paths.get(args[1]), StandardCharsets.UTF_8);
        List<String> out = new ArrayList<>();
        {
            java.util.Date now = java.util.Date.from(java.time.OffsetDateTime.parse("2026-10-18T09:00:00+02:00").toInstant());
            com.joestelmach.natty.Parser natty = new com.joestelmach.natty.Parser();
            java.text.SimpleDateFormat iso = new java.text.SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss");
            edu.stanford.nlp.pipeline.AnnotationPipeline sutime = null;
            for (String line : lines) {
                String[] cv = line.split("\t", 2);
                String config = cv[0];
                String s = new String(Base64.getDecoder().decode(cv[1]), StandardCharsets.UTF_8);
                try {
                    switch (config) {
                        case "javatime-iso": out.add(javatime(s, false)); break;
                        case "javatime-formats": out.add(javatime(s, true)); break;
                        case "natty-null": {
                            List<com.joestelmach.natty.DateGroup> g = natty.parse(s, now);
                            out.add(g.isEmpty() || g.get(0).getDates().isEmpty() ? "" : iso.format(g.get(0).getDates().get(0)));
                            break;
                        }
                        case "sutime-nodct": case "sutime-dct": {
                            if (sutime == null) {
                                sutime = new edu.stanford.nlp.pipeline.AnnotationPipeline();
                                sutime.addAnnotator(new edu.stanford.nlp.pipeline.TokenizerAnnotator(false));
                                sutime.addAnnotator(new edu.stanford.nlp.pipeline.WordsToSentencesAnnotator(false));
                                sutime.addAnnotator(new edu.stanford.nlp.pipeline.POSTaggerAnnotator(false));
                                sutime.addAnnotator(new edu.stanford.nlp.time.TimeAnnotator("sutime", new java.util.Properties()));
                            }
                            edu.stanford.nlp.pipeline.Annotation a = new edu.stanford.nlp.pipeline.Annotation(s);
                            if (config.equals("sutime-dct"))
                                a.set(edu.stanford.nlp.ling.CoreAnnotations.DocDateAnnotation.class, "2026-01-01");
                            sutime.annotate(a);
                            List<edu.stanford.nlp.util.CoreMap> t = a.get(edu.stanford.nlp.time.TimeAnnotations.TimexAnnotations.class);
                            out.add(t == null || t.isEmpty() ? ""
                                    : full(t.get(0).get(edu.stanford.nlp.time.TimeAnnotations.TimexAnnotation.class).value()));
                            break;
                        }
                        default: throw new IllegalArgumentException("unknown config " + config);
                    }
                } catch (IllegalArgumentException e) { throw e; }
                catch (Exception e) { out.add("EXC:" + e.getClass().getName() + ": " + e.getMessage()); }
            }
        }
        for (String o : out) System.out.println(o.replace("\n", " "));
    }
}
