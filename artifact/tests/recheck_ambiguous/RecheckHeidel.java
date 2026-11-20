// RecheckHeidel.java (2026-11-19, claude): heideltime-nodct called directly, as the registry documents it, for
// test_ambiguous_recheck.py; its own class because HeidelTime runs on its own classpath (lib-heideltime/*, CoreNLP 3.9.2).
//   java RecheckHeidel heideltime <file> <config.props>
// Same input and output as RecheckJvm.java.
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class RecheckHeidel {
    static final Pattern FULL = Pattern.compile("^\\d{4}-\\d{2}-\\d{2}(T\\d{2}:\\d{2}(:\\d{2})?)?$");
    static final Pattern TIMEX = Pattern.compile("<TIMEX3[^>]*\\bvalue=\"([^\"]*)\"");

    static String full(String v) { return v != null && FULL.matcher(v).matches() ? v : ""; }

    public static void main(String[] args) throws Exception {
        List<String> lines = Files.readAllLines(Paths.get(args[1]), StandardCharsets.UTF_8);
        List<String> out = new ArrayList<>();
        {
            de.unihd.dbs.heideltime.standalone.HeidelTimeStandalone ht = new de.unihd.dbs.heideltime.standalone.HeidelTimeStandalone(
                de.unihd.dbs.uima.annotator.heideltime.resources.Language.ENGLISH,
                de.unihd.dbs.heideltime.standalone.DocumentType.NARRATIVES,
                de.unihd.dbs.heideltime.standalone.OutputType.TIMEML, args[2],
                de.unihd.dbs.heideltime.standalone.POSTagger.NO);
            for (String line : lines) {
                String s = new String(Base64.getDecoder().decode(line.split("\t", 2)[1]), StandardCharsets.UTF_8);
                try {
                    Matcher m = TIMEX.matcher(ht.process(s));
                    out.add(m.find() ? full(m.group(1)) : "");
                } catch (Exception e) { out.add("EXC:" + e.getClass().getName() + ": " + e.getMessage()); }
            }
        }
        for (String o : out) System.out.println(o.replace("\n", " "));
    }
}
