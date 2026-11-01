import de.unihd.dbs.heideltime.standalone.*;
import de.unihd.dbs.uima.annotator.heideltime.resources.Language;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.regex.*;

/**
 * HeidelTimeServer: HeidelTime over the same line protocol as the others.
 *
 * HeidelTime is configured with the Stanford POS tagger rather than TreeTagger.
 * That is a licensing decision as much as a technical one: TreeTagger is free
 * for research and evaluation but not for commercial use, and bundling it would
 * constrain what the reproducibility package can ship. The Stanford tagger is
 * already present for SUTime, so both taggers run on the same POS model.
 *
 * Like SUTime, HeidelTime emits TIMEX3 and is mapped to ISO 8601 only where the
 * mapping is deterministic; underspecified values are reported UNMAPPABLE
 * rather than counted wrong.
 *
 * Modes:
 *   nodct  DocumentType.NARRATIVES, no document creation time
 *   dct    DocumentType.NEWS, document creation time fixed at 2026-01-01
 */
public class HeidelTimeServer {

    static final Pattern TIMEX_VALUE = Pattern.compile("<TIMEX3[^>]*\\bvalue=\"([^\"]*)\"");
    static final Pattern FULL_DATE = Pattern.compile("^(\\d{4})-(\\d{2})-(\\d{2})$");
    static final Pattern FULL_DATETIME =
        Pattern.compile("^(\\d{4})-(\\d{2})-(\\d{2})T(\\d{2}):(\\d{2})(?::(\\d{2}))?$");

    static String toIso(String v) {
        if (v == null) return null;
        Matcher m = FULL_DATETIME.matcher(v);
        if (m.matches()) {
            String sec = m.group(6) == null ? "00" : m.group(6);
            return m.group(1) + "-" + m.group(2) + "-" + m.group(3) + "T"
                 + m.group(4) + ":" + m.group(5) + ":" + sec;
        }
        if (FULL_DATE.matcher(v).matches()) return v + "T00:00:00";
        return null;
    }

    public static void main(String[] args) throws Exception {
        String mode = args.length > 0 ? args[0] : "nodct";
        String config = args.length > 1 ? args[1] : "config.props";

        DocumentType dt = mode.equals("dct") ? DocumentType.NEWS : DocumentType.NARRATIVES;
        // POS tagger is selectable: "no" needs no external tagger at all and so
        // has no licensing or version constraint. HeidelTime 2.2.1's Stanford
        // wrapper targets the CoreNLP 3.3-era API and does not load against
        // 3.9.2 or 4.5.7; TreeTagger is free for research but not commercial
        // use, which would constrain the reproducibility package.
        String taggerName = args.length > 2 ? args[2] : "no";
        POSTagger tagger = POSTagger.valueOf(taggerName.toUpperCase());
        HeidelTimeStandalone ht = new HeidelTimeStandalone(
            Language.ENGLISH, dt, OutputType.TIMEML, config, tagger);

        Date dct = new GregorianCalendar(2026, Calendar.JANUARY, 1).getTime();

        BufferedReader in = new BufferedReader(
            new InputStreamReader(System.in, StandardCharsets.UTF_8));
        PrintWriter out = new PrintWriter(
            new OutputStreamWriter(System.out, StandardCharsets.UTF_8), true);

        System.err.println("HeidelTimeServer ready (" + mode + ")");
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
                String xml = mode.equals("dct") ? ht.process(s, dct) : ht.process(s);
                Matcher m = TIMEX_VALUE.matcher(xml == null ? "" : xml);
                if (!m.find()) { out.println("NULL"); continue; }
                String v = m.group(1);
                String iso = toIso(v);
                out.println(iso != null ? iso : "UNMAPPABLE:" + v);
            } catch (Exception e) {
                out.println("ERROR:" + e.getClass().getSimpleName());
            }
        }
    }
}
