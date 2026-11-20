"""
Tests of the command line: the verbs of the paper's container table, in its three groups and order, each a module
with its arguments and an entry point, and compare end to end.

    pytest tests/test_cli.py
"""
import importlib

from pytest import mark

from messy_datetimes.cli import GROUPS, main

TABLE_6 = ["parsers", "models", "prompts", "compare", "run", "score", "sample", "cascade", "batch", "columns", "generate", "transduce", "infer", "coverage", "ambiguous", "scan", "pool", "label"]
# coverage (review item E11, the README's "Coverage against tabular files") is not in the paper's table, nor is ambiguous
# (the order-ambiguous dates, scored apart: the README's "Order-ambiguous dates")


def test_the_verbs_of_table_6():
    assert [g for g, _ in GROUPS] == ["Inspect", "Reproduce", "Rebuild"]
    assert [v for _, verbs in GROUPS for v, _ in verbs] == TABLE_6


@mark.parametrize("verb", TABLE_6)
def test_each_verb_is_a_module(verb):
    m = importlib.import_module(f"messy_datetimes.verbs.{verb}")
    assert callable(m.add_arguments) and callable(m.main)
    assert m.__doc__ and m.__doc__.startswith(f"\n{verb}:")


def test_compare_end_to_end(capsys):
    assert main(["compare", "2024-10-30", "2024-10-30 00:00"]) == 0
    assert main(["compare", "2022-01-11T23:21:22+05:30", "2022-01-11T23:21:22"]) == 1
    assert main(["compare", "NONE"]) == 0
    assert main(["compare", "May 6th", "2026-05-06"]) == 2
    assert capsys.readouterr().out.split() == ["correct", "wrong", "correct"]


def test_help_lists_every_verb(capsys):
    assert main([]) == 0
    out = capsys.readouterr().out
    assert all(v in out for v in TABLE_6)


def test_a_missing_file_is_one_line(monkeypatch, capsys):
    compare = importlib.import_module("messy_datetimes.verbs.compare")

    def missing(a):
        raise FileNotFoundError(2, "No such file or directory", "frame.parquet")
    monkeypatch.setattr(compare, "main", missing)
    assert main(["compare", "2024-10-30", "2024-10-30"]) == 2
    assert capsys.readouterr().err.strip() == "messy-datetimes compare: No such file or directory: frame.parquet"
