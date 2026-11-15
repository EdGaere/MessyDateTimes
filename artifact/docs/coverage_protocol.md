# Coverage against tabular files: protocol

Review item E11. Fixed on 2026-11-13, before the full run. Every result produced before the commit of this file is
a pilot result and is labelled as such.

Question: of the non-canonical datetime values found in public tabular files, what share is written in a way the
benchmark already holds?

The task is report-only. No benchmark file, label, sample or score changes. No tabular value is labelled with a
reference reading, and no system is scored on tabular values.

## 1. Corpora

Four frames of public tabular files, those sampled for the MESSY CSV coverage survey: Common Crawl CSV, GitTables,
data.europa.eu, opendata.swiss. They are public tabular files, not a sample of database loads.

- The survey kept ledgers, not raw files. Its fetch ledgers hold, for each file fetched without error, the URL or
  the WARC byte range and the SHA-256 of the bytes: 1,014,252 files of Common Crawl, 94,312 of GitTables, 94,596 of
  data.europa.eu, 5,779 of opendata.swiss.
- Every such file is fetched again by its recorded identifier with the survey's own fetch functions. Common Crawl
  is read by a range request for the recorded WARC record; nothing is crawled. A file that can no longer be
  fetched is left out and counted. A file whose bytes differ from the recorded SHA-256 is kept and counted.
- Common Crawl, amended on 2026-11-13 after the commit of this file and before any full-run result was read:
  Common Crawl serves about 2.5 range requests per second without throttling (the survey's note; its own fetch
  of the 1,014,252 files took 112 hours), so the full list cannot be fetched again within the three days of this
  task. The frame is a seeded draw of 100,000 of the 1,014,252 files (the first 100,000 of a shuffle with seed
  20261113; four workers, 0.4 s between requests), about the size of the GitTables and data.europa.eu frames.
  A first unpaced start in ledger order (1,500 files) was stopped and its output set aside unread. The other
  three frames use every fetched file of the survey.
- data.europa.eu, noted on 2026-11-14 during the fetch, before any full-run result was read: the host
  `api.dane.gov.pl` (the Polish portal, 16,050 of the frame's 94,596 files) does not accept a connection from the
  machine of the run; 9,741 requests in a row timed out. Its remaining files are counted as not fetchable
  without a further request. This follows the rule above; no rule changes.
- Text files only (CSV, TSV). A payload that is a zip, a spreadsheet, a PDF, parquet, markup or binary is left out
  and counted. Cells typed as dates inside Excel or parquet are out of scope.
- Reader, fixed: the bytes are decoded by BOM, else as UTF-8, else as Windows-1252; DuckDB 1.2.2 reads the text
  with `read_csv(all_varchar=true)` and its sniffer's defaults; the header is the sniffer's (`sniff_csv`,
  HasHeader). A file the reader cannot open, or does not finish in 300 seconds, is left out and counted. No file is
  repaired.
- Addendum, 2026-11-15 (reader version, as run): the full run read every file once, with DuckDB 1.2.2 under
  Python 3.10 (`cov_extract.py`). The artefact's container ships DuckDB 1.4.4; `messy-datetimes coverage` recomputes
  the figures from the stored counts per column and does not read the files again, so the container's reader version
  does not enter the figures.
- A file without a detected header has no rule A column.

## 2. Candidate rules

Neither rule uses the benchmark's formats, its pattern list or a parser under test.

**Rule A, primary: column name.** The header is split into tokens on camelCase and on every character that is not
a letter, lower-cased, diacritics removed. A column is a candidate when a whole token is one of

    date, datetime, timestamp, dob, birthdate, datum, fecha

or one of `created`, `updated`, `modified`, `published` not followed by the token `by`. A compound holding such a
token matches (`start_date`, `EndDate`, `created_at`). Every non-empty cell of a candidate column is a candidate
value. Tableau's study selects columns by name in the same way.

This list is the narrowed one (owner's decision of 2026-11-13, after the pilot). The pilot's list also held the
bare tokens `time`, `start`, `end`, `birth`, `expiry`, the equivalents of the whole list in eleven languages
(among them `data`, `fine`, `ora`, `fin`) and matched stems inside a token. Those homographs pulled text and
integer columns into the candidates. The narrowed list trades recall for precision. It misses, among others, the
Italian, Portuguese and Polish `data` columns, headers written without a separator (`startdate`, `Geburtsdatum`)
and columns named `time`. The pilot figure under the original list stays in the README as a secondary row.

**Rule B, robustness: content.** A column that rule A does not select is a candidate when at least 80% of its
non-empty cells hold a four-digit year from 1900 to 2100, not adjacent to another digit, or a month name (CLDR,
wide or abbreviated, three letters or more, of en, de, fr, it, es, pt, nl, pl, sv, da, nb, fi, cs). Rule B is
reported separately and never pooled with rule A.

**Text handling.** As in the paper: a line break or tab inside a cell becomes the characters `\n` or `\t`, spaces
and such escapes at either end are trimmed, nothing else is cleaned. A cell that is empty after trimming, or one
of the paper's missing-value tokens (`null`, `nan`, `undefined`, `n/a`, `na`, `-`, `--`, `none`, `nil`, `false`,
`0`, `tbd`, `tba`, `n.a.`, `unknown`, case-insensitive), counts as empty and is not a candidate.

## 3. Filters and grouping

The filters of Section 3.1, in the paper's order, with the artefact's code (`messy_datetimes.rebuild`). The commits
of paper and artefact are recorded in every output. No commit is recorded anywhere as "the submitted build"; the
heads of branch `review_cuts` at the time of the run are used.

1. Canonical ISO 8601 once trimmed (rule on the value).
2. Properties holding a time or a count: a rule on four schema.org property names. It has no analogue in a
   tabular file and removes nothing.
3. Placeholder dates and epoch numbers (rule on the format's most frequent string) and sentinel dates (rule on the
   value).
4. Surrounding text, URL or code, several dates, relative expression, non-Gregorian calendar (questionnaire).
5. Neither a date nor a time (questionnaire).
6. Near-canonical ISO 8601 (rule on the format, where the questionnaire says canonical or near-canonical).
7. Order-ambiguous numeric dates (rule on the value; other cells of the column are not used).

Questionnaire: the labelling model's (Gemma 4 31B, temperature 0), once per format, on the format's most frequent
string. A format the web scan judged keeps its stored answer and its stored rules, whether or not it reached the
web pool. A format new to the tabular files is judged by the same model with the same request. A new format
without an answer is *unjudged*; its values count as unjudged unless a value rule (1, 3, 7) already removes them.
"Most frequent string" of a new format: the most frequent among the up to three most frequent strings kept per
format and column.

What remains is the tabular pool. Format, pattern and family of each value come from the benchmark's grouping code
(Section 3.2). A new format takes the web family of its unmerged family name; one whose unmerged name does not
occur in the web pool takes its date class's "other" family.

## 4. Measures

The web pool is the benchmark's 144,500 formats, 13,936 patterns and 100 families.

| Measure | Definition |
|---|---|
| Format coverage | share of the tabular pool whose digit-masked format occurs in the web pool |
| **Pattern coverage** | share whose pattern occurs in the web pool |
| Family coverage | share whose family is a named family ("other" and "rare" excluded); partly by construction, never the headline |

Weightings:

1. **equal weight per source** (website host for Common Crawl, repository owner for GitTables, publishing
   organization for opendata.swiss, download host for data.europa.eu, whose ledger holds no publisher): the mean
   over sources of the share within the source;
2. equal weight per column;
3. per cell occurrence.

**Headline: pattern coverage under rule A, pooled frames, equal weight per source** (owner's decision of
2026-11-13). Per cell, a few very large portal files carry the figure; per-cell and per-column figures are
secondary rows, with the share of the largest source beside the per-cell row.

Every figure is reported twice, with the unjudged values counted as covered and as uncovered, and with a 95%
bootstrap interval over sources (2,000 draws, seed 20261113).

Also reported, per frame: the filter table (candidates, share removed by each filter, pool; the web's canonical
share is 84.1%); the family mix beside the web's, with the rank correlation; the 30 most frequent uncovered
patterns with occurrences, number of sources and three verbatim examples.

Amended after the full run (owner's review of 2026-11-14; no figure changes): the residue table lists the 30 uncovered
patterns found in the most sources, ties broken by occurrences (the 30 most frequent stay in the JSON as
`residue_by_occurrences`); GitTables sources, GitHub accounts, are not named; beside each weighting the largest share
of its weight one source holds.

## 5. Questionnaire rounds

New formats are judged in descending order of their weight in the headline (the sum over sources of the format's
share of the source's pool and unjudged values), in rounds, each followed by a re-measurement. The rounds end
when the two bounds of the headline (unjudged as covered, unjudged as uncovered) are within two percentage points
of each other, or after one day of questionnaire time, whichever comes first. If the day ends first, both bounds
are reported as the result.

Deviation, 2026-11-15 (after the full run; not in the protocol as fixed). The residue ranked by sources showed case
numbers, decimals and a whole CSV row admitted as datetimes by the first reading, which sees one string of a format.
On the owner's decision a second reading by the same reader (Gemma 4 31B, temperature 0) judged every format of the
pool that the web pool does not hold, 4,263 formats under both rules, whether or not its pattern is covered, with the
same questionnaire plus the names of the format's columns (with their cell counts) and up to five of its strings
(`cov_rejudge.py`; a reply that did not validate twice, 2 formats, keeps the first reading). In that run a format
leaves the pool when the second reading gives it another fate; no format enters the pool through it. The same day the
owner decided that the first reading stays the result: the headline and the paper carry its figures, and the second
reading is reported as a sensitivity row with what it changes (`cov_report.py --sensitivity`). Both runs are measured
from the same commit.

## 6. Conclusions under the tabular mix

No new inference. With the per-family accuracies of the silver tier, Both is recomputed for each system with the
tabular pool's family shares as weights, the shares taken with equal weight per source. Values whose pattern is
not in the web pool are left out; their share is stated. Reported: the change per system against the
web-weighted Both; the frontier of Section 5.1 under tabular weights, with the rows that enter and leave; whether
any system meets both thresholds of Section 5.1 (at most 100 ms per value, Both of at least 99%). Amended 2026-11-14 (owner): every Both under either weighting, and the change, carries a 95% bootstrap interval
(2,000 paired draws: the formats of the silver tier redrawn inside each family as the scorer does, and the tabular
sources redrawn independently); a change of order between two systems counts as supported when the interval of their
difference excludes zero under both weightings, on opposite sides. Caveat, stated
in the output: the mix of formats inside a family may differ between the two sources. Section 5.1 of the paper is
not changed by this task.

## 7. Hand check

`coverage_candidates_sheet.csv`: 150 candidate values under rule A, drawn with seed 20261113 with probability
proportional to occurrence, in equal numbers per frame as far as each frame has candidates; the value only, with
the columns `is_datetime` (yes / no / with surrounding text) and `note` for the owner. Frame, column name and the
filters' verdict are in a separate key file. Until the sheet returns, every output says that the candidate rule is
unverified.

## 8. Stop and report

- The tabular pool of the pooled frames holds fewer than 100,000 values under rule A.
- The headline, unjudged counted as covered, is below 80%.
- A system meets both thresholds (at most 100 ms, at least 99%) under tabular weights: that changes the abstract.
- The day of questionnaire time ends with the bounds more than two points apart: both bounds are reported.

Reported, no longer a stop (owner's decision of 2026-11-13): one source holding more than 25% of the pool (it
concerns the per-cell row only); a change of frontier membership.

## 9. Pilot (2026-11-13, before this protocol)

5,000 files per frame, drawn with seed 20261113 from the survey's fetched files, under the original word list,
per-cell headline, questionnaire on the 5,000 most frequent new formats of each rule. Rule A, pooled: 147,261,052
candidates, pool 20,324,649, pattern coverage per cell 95.6% to 98.3% (unjudged uncovered, covered), per source
64.6% to 97.3%; largest source 26.5% of the pool; frontier membership changed under per-cell family weights. Two
stop conditions of the first protocol held. The same candidates re-filtered with the narrowed list (columns that no
longer match are dropped, not re-tested under rule B): 60,038,020 candidates, pool 2,019,524, unjudged formats
8,968 in place of 372,712. Pilot outputs: `coverage_tabular_pilot.json`.

## 10. What this task does not do

It adds no tabular value to the benchmark, its tiers or its samples; labels no tabular value and scores no system
on one; uses no parser under test and no benchmark pattern to decide which cells are datetimes; does not report
family coverage as the headline; makes no claim about enterprise data, which stays unmeasured.
