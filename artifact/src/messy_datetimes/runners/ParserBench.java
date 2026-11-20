import com.joestelmach.natty.DateGroup;
import de.unihd.dbs.heideltime.standalone.DocumentType;
import de.unihd.dbs.heideltime.standalone.HeidelTimeStandalone;
import de.unihd.dbs.heideltime.standalone.OutputType;
import de.unihd.dbs.heideltime.standalone.POSTagger;
import de.unihd.dbs.uima.annotator.heideltime.resources.Language;
import edu.stanford.nlp.ling.CoreAnnotations;
import edu.stanford.nlp.pipeline.*;
import edu.stanford.nlp.time.TimeAnnotations;
import edu.stanford.nlp.time.TimeAnnotator;
import edu.stanford.nlp.time.TimeExpression;
import edu.stanford.nlp.util.CoreMap;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.text.SimpleDateFormat;
import java.util.*;
import java.util.concurrent.*;
import java.util.regex.Matcher;

/**
 * ParserBench: gate and time the JVM parsers of Table 2 on their native call, on gpu01.
 *
 * Per-string logic is the servers' own: JavaTimeServer.parseIso / parseFormats, SUTimeServer.toIso and
 * HeidelTimeServer.toIso are called directly; the inline bodies of the Natty, SUTime and HeidelTime
 * server loops are reproduced line for line. Returns the ISO string, or null where the server prints
 * NULL, UNMAPPABLE:v or ERROR:t (the harness records no prediction for all three).
 *
 *   java ParserBench gate <parser> gate.b64 gate.refms out.txt
 *   java ParserBench time <parser> pool.b64 <threads> <per_rep>     (10 reps, 1,000 warm-up)
 *
 * parsers: javatime-iso javatime-formats natty-null sutime-nodct sutime-dct heideltime-nodct
 * All cores: one parser instance per thread, the repetition's strings split into equal contiguous
 * chunks, one per thread. Parser construction is outside the timed region.
 *
 * edward | 2026-10-03
 */
public class ParserBench {

    interface P { String parse(String s, Date ref) throws Exception; }

    /** -Dmessy.strict=true: an exception in a parse is rethrown (a harness error), not taken as no answer */
    static final boolean STRICT = Boolean.getBoolean("messy.strict");

    static P make(String parser) throws Exception {
        switch (parser) {
            case "javatime-iso": return (s, ref) -> nul(JavaTimeServer.parseIso(s));
            case "javatime-formats": return (s, ref) -> nul(JavaTimeServer.parseFormats(s));
            case "natty-null": {
                com.joestelmach.natty.Parser parser0 = new com.joestelmach.natty.Parser();
                SimpleDateFormat iso = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.US);
                SimpleDateFormat day = new SimpleDateFormat("yyyy-MM-dd", Locale.US);
                return (s, ref) -> {
                    try {
                        List<DateGroup> groups = ref == null ? parser0.parse(s) : parser0.parse(s, ref);
                        if (groups.isEmpty() || groups.get(0).getDates().isEmpty()) return null;
                        // DateGroup.isTimeInferred(): the value holds no time and Natty filled in the reference
                        // time; the date alone is returned then (2026-11-13)
                        Date d = groups.get(0).getDates().get(0);
                        return groups.get(0).isTimeInferred() ? day.format(d) : iso.format(d);
                    } catch (Exception e) { if (STRICT) throw e; return null; }
                };
            }
            case "sutime-nodct":
            case "sutime-dct": {
                boolean dct = parser.equals("sutime-dct");
                Properties props = new Properties();
                AnnotationPipeline pipeline = new AnnotationPipeline();
                pipeline.addAnnotator(new TokenizerAnnotator(false));
                pipeline.addAnnotator(new WordsToSentencesAnnotator(false));
                pipeline.addAnnotator(new POSTaggerAnnotator(false));
                pipeline.addAnnotator(new TimeAnnotator("sutime", props));
                return (s, ref) -> {
                    try {
                        Annotation annotation = new Annotation(s);
                        if (dct) annotation.set(CoreAnnotations.DocDateAnnotation.class, "2026-01-01");
                        pipeline.annotate(annotation);
                        List<CoreMap> timexes = annotation.get(TimeAnnotations.TimexAnnotations.class);
                        if (timexes == null || timexes.isEmpty()) return null;
                        String value = timexes.get(0).get(TimeExpression.Annotation.class).getTemporal().getTimexValue();
                        return SUTimeServer.toIso(value);
                    } catch (Exception e) { if (STRICT) throw e; return null; }
                };
            }
            case "heideltime-nodct": {
                String config = System.getProperty("heideltime.config");
                HeidelTimeStandalone ht = new HeidelTimeStandalone(
                    Language.ENGLISH, DocumentType.NARRATIVES, OutputType.TIMEML, config, POSTagger.NO);
                return (s, ref) -> {
                    try {
                        String xml = ht.process(s);
                        Matcher m = HeidelTimeServer.TIMEX_VALUE.matcher(xml == null ? "" : xml);
                        if (!m.find()) return null;
                        return HeidelTimeServer.toIso(m.group(1));
                    } catch (Exception e) { if (STRICT) throw e; return null; }
                };
            }
        }
        throw new IllegalArgumentException(parser);
    }

    static String nul(String v) { return "NULL".equals(v) ? null : v; }

    static List<String> readB64(String file) throws IOException {
        List<String> out = new ArrayList<>();
        for (String l : Files.readAllLines(Paths.get(file), StandardCharsets.US_ASCII))
            if (!l.isEmpty()) out.add(new String(Base64.getDecoder().decode(l), StandardCharsets.UTF_8));
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0], parser = args[1];
        if (mode.equals("gate")) {
            List<String> xs = readB64(args[2]);
            List<String> refs = Files.readAllLines(Paths.get(args[3]));
            P p = make(parser);
            try (PrintWriter out = new PrintWriter(new OutputStreamWriter(new FileOutputStream(args[4]), StandardCharsets.UTF_8))) {
                for (int i = 0; i < xs.size(); i++) {
                    String r = p.parse(xs.get(i), new Date(Long.parseLong(refs.get(i).trim())));
                    out.println(r == null ? "None" : r);
                }
            }
            return;
        }
        List<String> pool = readB64(args[2]);
        int threads = Integer.parseInt(args[3]), perRep = Integer.parseInt(args[4]), reps = 10, warmup = 1000;
        List<String> w = pool.subList(0, warmup), timed = pool.subList(warmup, pool.size());
        ExecutorService ex = Executors.newFixedThreadPool(threads);
        // one parser per thread, built before timing
        List<P> ps = new ArrayList<>();
        List<Future<P>> fs = new ArrayList<>();
        for (int t = 0; t < threads; t++) fs.add(ex.submit(() -> make(parser)));
        for (Future<P> f : fs) ps.add(f.get());
        run(ex, ps, w);
        for (int rep = 0; rep < reps; rep++) {
            List<String> xs = timed.subList(rep * perRep, (rep + 1) * perRep);
            long t0 = System.nanoTime();
            run(ex, ps, xs);
            double secs = (System.nanoTime() - t0) / 1e9;
            System.out.printf(Locale.US, "{\"parser\": \"%s\", \"runtime\": \"jvm\", \"workers\": %d, \"batch\": \"row\", \"rep\": %d, \"strings\": %d, \"total_s\": %.6f, \"strings_per_s\": %.3f, \"ms_per_string\": %.6f}%n",
                parser, threads, rep + 1, xs.size(), secs, xs.size() / secs, 1000 * secs / xs.size());
            System.out.flush();
        }
        ex.shutdown();
    }

    static void run(ExecutorService ex, List<P> ps, List<String> xs) throws Exception {
        int n = ps.size(), chunk = (xs.size() + n - 1) / n;
        List<Future<?>> fs = new ArrayList<>();
        for (int t = 0; t < n; t++) {
            final P p = ps.get(t);
            final List<String> part = xs.subList(Math.min(xs.size(), t * chunk), Math.min(xs.size(), (t + 1) * chunk));
            fs.add(ex.submit(() -> { for (String s : part) { try { p.parse(s, null); } catch (Exception ignored) { } } return null; }));
        }
        for (Future<?> f : fs) f.get();
    }
}
