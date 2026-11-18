# Third-party software in the container image

Our code (the `messy_datetimes` package, the runners, the harness) is MIT-licensed. The repository holds no
third-party binary: the Dockerfile downloads every library below **at build time** from its upstream (PyPI, npm, Maven
Central, the HeidelTime GitHub release, the official Docker images), pinned to the versions the paper ran. A built
image, and the image we publish at `ghcr.io/edgaere/messydatetimes`, does contain these binaries, so publishing the
image redistributes them, the GPL-3 ones included (Stanford CoreNLP with its models, HeidelTime): each is unmodified
and its source is public at the upstream named here.

## Parsers

| Component | Version | Licence | Fetched from | Used by |
|---|---|---|---|---|
| dateparser | 1.4.1 | BSD-3-Clause | PyPI | dateparser-* |
| python-dateutil | 2.9.0.post0 | Apache-2.0 / BSD-3-Clause | PyPI | dateutil-* (and the sentinel rule) |
| fuzzy-date | 0.7.0 | MIT | PyPI | fuzzydate-null |
| duckdb | 1.4.4 | MIT | PyPI | duckdb-* |
| PostgreSQL | 18 (the apt repository's current 18.x; the paper ran 18.6) | PostgreSQL Licence | apt.postgresql.org | postgres-* |
| psycopg | 3.3.8 | LGPL-3.0 | PyPI | postgres-* |
| MySQL Community Server | 8.4.11 (Oracle's generic Linux tarball, minimal build) | GPL-2.0 with the Universal FOSS Exception | cdn.mysql.com | mysql-* |
| mysql-connector-python | 26.10.0 | GPL-2.0 with the Universal FOSS Exception | PyPI | mysql-* |
| SQLite | the interpreter's own (the paper ran 3.54.1) | public domain | python.org image | sqlite-* |
| pandas | 3.1.1 | BSD-3-Clause | PyPI | pandas-* |
| polars | 2.1.0 | MIT | PyPI | polars-null |
| pytz 2025.1, regex 2024.11.6, six 1.17.0, tzlocal 5.4.4 | | MIT, Apache-2.0, MIT, MIT | PyPI | dateparser's dependencies |
| DataPrep | 0.4.4 | MIT | PyPI | dataprep-null, in its own CPython 3.10.12 environment: 146 packages, every one listed with its licence in `dataprep-licences.tsv` (permissive except certifi, fqdn, tqdm: MPL-2.0; python-stdnum: LGPL-2.1+) |
| chrono-node | 2.10.1 | MIT | npm | chrononode-null |
| Node.js | 24.19.0 | MIT (and its bundled dependencies' licences) | `node:24.19.0-bookworm-slim` | chrononode-null, jsdate-null |
| Natty | 0.13 | MIT | Maven Central | natty-null |
| Stanford CoreNLP (SUTime) | 4.5.7, with its models jar | **GPL-3.0** | Maven Central | sutime-* (and natty-null, javatime-* share its classpath) |
| Stanford CoreNLP | 3.9.2 | **GPL-3.0** | Maven Central | heideltime-nodct (HeidelTime's own classpath) |
| HeidelTime standalone | 2.2.1 | **GPL-3.0** | github.com/HeidelTime/heideltime release VERSION2.2.1 (SHA-256 pinned) | heideltime-nodct |
| Eclipse Temurin JRE / JDK | 21.0.12.1+1 | GPL-2.0 with the Classpath Exception | `eclipse-temurin:21.0.12.1_1-*-noble` | the JVM parsers |
| CPython | 3.12.15 (image), 3.10.12 (DataPrep, python-build-standalone via uv 0.12.20) | PSF-2.0 | `python:3.12.15-slim-bookworm`, uv | all |

## The JVM classpaths (`mvn dependency:copy-dependencies` of `jvm/pom-parsers.xml` and `jvm/pom-heideltime.xml`)

The same artifacts, byte for byte (MD5), as the paper's environment.

`/opt/jvm/lib` (natty-null, sutime-*, javatime-*): stanford-corenlp 4.5.7 and 4.5.7-models (GPL-3.0); natty 0.13 (MIT);
the HeidelTime 2.2.1 jar (GPL-3.0, compile-time only for the runner); antlr-runtime 3.5.2 (BSD); backport-util-concurrent
3.1 (public domain); commons-codec 1.5, commons-lang 2.6, commons-lang3 3.3.1, commons-logging 1.1.1, ejml-* 0.39,
joda-time 2.10.5, jollyday 0.4.9, jsr305 3.0.2, lucene-* 7.5.0, xercesImpl 2.12.2, xalan 2.7.3, serializer 2.7.3,
xml-apis 1.4.01 (Apache-2.0); ical4j 1.0.2 (BSD-3-Clause, iCal4j licence); protobuf-java 3.19.6 (BSD-3-Clause); slf4j-api
1.7.10 (MIT); xom 1.3.9 (LGPL-2.1); istack-commons-runtime 3.0.7, javax.json 1.0.4, javax.activation-api 1.2.0,
jaxb-api 2.4.0-b180830.0359, jaxb-impl 2.4.0-b180830.0438 (CDDL-1.1 / GPL-2.0 with the Classpath Exception);
jakarta.servlet-api 4.0.4 (EPL-2.0 / GPL-2.0 with the Classpath Exception); AppleJavaExtensions 1.4 (Apple licence).

`/opt/jvm/lib-heideltime` (heideltime-nodct): the HeidelTime 2.2.1 jar and stanford-corenlp 3.9.2 (GPL-3.0); ejml 0.23
(LGPL); xom 1.2.10 (LGPL-2.1); commons-lang3 3.3.1, joda-time 2.9.4, jollyday 0.4.9, lucene-* 4.10.3, xercesImpl 2.8.0,
xalan 2.7.0, xml-apis 1.3.03 (Apache-2.0); protobuf-java 3.2.0 (BSD-3-Clause); slf4j-api 1.7.12 (MIT); javax.json 1.0.4,
javax.activation-api 1.2.0, javax.servlet-api 3.0.1, jaxb-api, jaxb-core 2.3.0.1, jaxb-impl (CDDL / GPL-2.0 with the
Classpath Exception); AppleJavaExtensions 1.4 (Apple licence).

The runners that call CoreNLP and HeidelTime (`src/messy_datetimes/runners/*.java`) are our MIT code; MIT is compatible
with the GPL-3.0 of the combined program the image runs.
