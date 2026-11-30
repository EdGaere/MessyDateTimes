"""
cli.py: messy-datetimes <verb>, the verbs of the paper's container table, in three groups.

    Inspect     parsers, models, prompts, compare     the systems, their settings and the comparator
    Reproduce   run, score, sample, cascade, batch,   the scores on the released tiers; the column tier; the
                columns, generate, transduce, infer,  contamination samples; the order-ambiguous dates, scored apart
                coverage, contamination, ambiguous
    Rebuild     scan, pool, label                      bronze and silver from a WDC release

Each verb is a module of messy_datetimes.verbs with HELP, add_arguments(parser) and main(args) -> exit code; it is
imported only when it runs, so `compare` needs nothing beyond the standard library.
"""
import argparse
import importlib
import sys

from messy_datetimes import __version__

GROUPS = [
    ("Inspect", [("parsers", "List the 27 parser configurations and their settings"),
                 ("models", "List the 15 language models and their settings, one line per row of the paper's results"),
                 ("prompts", "Print every prompt verbatim: those of the language models, of induction and of the construction"),
                 ("compare", "Compare one answer with one reference (the paper's comparator)")]),
    ("Reproduce", [("run", "Run a system over a tier, timing each value"),
                   ("score", "Score answers on a tier or on the column tier, as the paper's section 'Scoring'"),
                   ("sample", "Draw a stratified sample; the defaults redraw silver"),
                   ("cascade", "Compose a parser followed by a language model from their answers (section 'Cascades')"),
                   ("batch", "Run and score in-prompt batching, k values per prompt (the README's batching section)"),
                   ("columns", "Draw the column tier: columns of m formats, prompt and held-out strings"),
                   ("generate", "Have a language model write a parser per column and k (induction)"),
                   ("transduce", "Have a language model answer a column's k values in one prompt (transduction)"),
                   ("infer", "Run a deterministic inferrer per column and k (format once, parse many)"),
                   ("coverage", "Recompute the coverage of public tabular files by the web pool from stored counts"),
                   ("contamination", "Score answers on the original and the rewritten contamination samples (section 'Contamination analysis')"),
                   ("ambiguous", "What the parsers answer on order-ambiguous dates (03/04/2020), scored apart")]),
    ("Rebuild", [("scan", "Read the datetime values of a WDC release and keep the non-canonical ones (section 'Record filtering')"),
                 ("pool", "Apply the other filters of section 'Record filtering' and build the pool"),
                 ("label", "Label a tier: reader, second reader, conventions (section 'Labelling and validation')")]),
]


def build_parser() -> argparse.ArgumentParser:
    epilog = "\n".join(f"{group}:\n" + "\n".join(f"  {verb:13s} {text}" for verb, text in verbs) for group, verbs in GROUPS)
    ap = argparse.ArgumentParser(
        prog="messy-datetimes", formatter_class=argparse.RawDescriptionHelpFormatter,
        description="MESSY DATETIMES: inspect the systems and the comparator, reproduce the scores on the released "
                    "tiers (gold and silver are fixed files), or rebuild bronze and silver from a WDC release. API keys "
                    "are read from ANTHROPIC_API_KEY and OPENAI_API_KEY, never from arguments.",
        epilog=epilog)
    ap.add_argument("--version", action="version", version=f"messy-datetimes {__version__}")
    sub = ap.add_subparsers(dest="verb", metavar="verb", help="one of the verbs below; <verb> --help for its options")
    for _, verbs in GROUPS:
        for verb, text in verbs:
            p = sub.add_parser(verb, description=text, formatter_class=argparse.RawDescriptionHelpFormatter)
            p.set_defaults(_module=f"messy_datetimes.verbs.{verb}")
            p._verb = verb
    return ap


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    ap = build_parser()
    # the verb's own arguments come from its module, imported only for the verb that runs
    sub = next(a for a in ap._actions if isinstance(a, argparse._SubParsersAction))
    verb = next((a for a in argv if a in sub.choices), None)
    if verb is None:
        if argv:
            ap.parse_args(argv)              # --version, --help, or an unknown verb: argparse answers and exits
        ap.print_help()
        return 0
    module = importlib.import_module(f"messy_datetimes.verbs.{verb}")
    p = sub.choices[verb]
    if getattr(module, "EPILOG", None):
        p.epilog = module.EPILOG
    module.add_arguments(p)
    args = ap.parse_args(argv)
    try:
        return int(module.main(args) or 0)
    except FileNotFoundError as e:           # a path that names no file: one line, not a traceback
        print(f"messy-datetimes {verb}: {e.strerror}: {e.filename}", file=sys.stderr)
        return 2
    except PermissionError as e:             # a directory of another user (a directory Docker created belongs to root)
        print(f"messy-datetimes {verb}: {e.strerror}: {e.filename} (a directory that docker -v created belongs to root: "
              "make it before the first docker run, or pass --data a directory of yours)", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
