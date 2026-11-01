"""
rebuild: the pipeline behind scan, pool and label (Sections 3.1 and 3.2), the paper's scripts taken into the package:

    scan.py        stream a WDC release, classify every date-typed literal, count forms, keep exemplars of new forms
    aggregate.py   sum the parts: records per known form and property, the new forms and their exemplar strings
    purity.py      the filter questionnaire (the reader on each form), the rules on the form, the field skeletons,
                   the families, the clean ISO control forms
    pool.py        the pool: every string of the retained forms with its records; the bronze reader input
    reader.py      the clients: the reader on any OpenAI-compatible endpoint, the second reader on the Anthropic API
    label.py       read every string, repair formats, re-read failures, the second reader, the rules, the exclusions
    dtlex.py       value classification and phenomenon flags (verbatim from the scan)
"""
