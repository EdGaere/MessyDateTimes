"""
Tests of the prompts registry (registry/prompts.json) and the prompts verb: the eight prompts of the paper, verbatim
from the authors' harness (phd/configs/prompts.json, 2026-11-01), and the batched prompt as the paper's appendix
prints it (bench_full/llm/batched/prompt.txt).

    pytest tests/test_prompts.py
"""
from messy_datetimes.cli import main
from messy_datetimes.registry import load
from messy_datetimes.runners.llm import render, render_batched

EIGHT = ["direct1", "direct2", "direct1_conv", "fs1", "fs2", "cot", "cot_fs1", "cot_fs2"]
NO_PREAMBLE = ("Never provide a preamble like 'sure', 'of course', 'here is the answer'. Answer the question directly. "
               "Do not provide an explanation.")
CONV = ("Write the moment the string denotes in ISO 8601: YYYY-MM-DDTHH:MM:SS for a date and time, YYYY-MM-DD for a "
        "date without a time. Keep a fraction of a second exactly as shown. If the string shows a time zone, append it "
        "as an offset +HH:MM or -HH:MM (Z, UTC and GMT are +00:00). If the string does not give a complete calendar "
        "date (day, month and year), answer NONE.")


def test_the_eight_prompts():
    prompts = load("prompts")["prompts"]
    assert [p for p, v in prompts.items() if v["group"] == "paper"] == EIGHT
    for p in EIGHT:
        assert "{input_sequence}" in prompts[p]["template"]
    assert {prompts[p]["system_prompt_name"] for p in ("cot", "cot_fs1", "cot_fs2")} == {"no_preamble_end_with_answer"}


def test_verbatim_templates():
    p = load("prompts")["prompts"]
    assert p["direct1"]["template"] == 'Here is a datetime : \n\n"{input_sequence}"\n\n. Translate the datetime to ISO-8601 format.'
    assert p["direct2"]["template"] == 'Convert the following datetime to ISO-8601 format: "{input_sequence}"'
    assert p["direct1_conv"]["template"] == p["direct1"]["template"] + " " + CONV
    assert p["direct2"]["system"] == NO_PREAMBLE
    assert p["cot"]["system"] == "Never provide a preamble like 'sure', 'of course', 'here is the answer'. End with the answer."
    assert p["cot_fs2"]["template"].endswith("End with the answer alone, in the form 'Answer: <ISO 8601 or NONE>'.")


def test_render_one_value():
    system, user = render("direct1", "11:57 AM")
    assert system == NO_PREAMBLE
    assert user == 'Here is a datetime : \n\n"11:57 AM"\n\n. Translate the datetime to ISO-8601 format.'


def test_batched_prompt_as_the_appendix_prints_it():
    system, user = render_batched(["2019,", "Tue, 29 Aug 2023 22:26:28 +0530", "01 &#x4E00;&#x6708; 1970"])
    assert system == "Never provide a preamble like 'sure', 'of course', 'here is the answer'."
    assert user == (
        "Here are 3 datetimes, numbered 1 to 3, one per line:\n\n1. 2019,\n2. Tue, 29 Aug 2023 22:26:28 +0530\n"
        "3. 01 &#x4E00;&#x6708; 1970\n\n. Translate each datetime to ISO-8601 format. Write the moment each string "
        "denotes in ISO 8601: YYYY-MM-DDTHH:MM:SS for a date and time, YYYY-MM-DD for a date without a time. Keep a "
        "fraction of a second exactly as shown. If the string shows a time zone, append it as an offset +HH:MM or "
        "-HH:MM (Z, UTC and GMT are +00:00). If the string does not give a complete calendar date (day, month and "
        "year), answer NONE. Answer with exactly 3 lines, numbered 1 to 3 in the same order, each in the form "
        "'<number>. <ISO 8601 or NONE>', nothing else.")
    _, one = render_batched(["2019,"])
    assert one.startswith("Here is a datetime, numbered:\n\n1. 2019,\n\n. Translate the datetime to ISO-8601 format.")
    assert one.endswith("Answer with exactly one line, in the form '1. <ISO 8601 or NONE>', nothing else.")


def test_prompts_verb(capsys):
    assert main(["prompts"]) == 0
    assert "cot_fs2" in capsys.readouterr().out
    assert main(["prompts", "--show", "direct2", "--value", "13-10-2025"]) == 0
    assert 'Convert the following datetime to ISO-8601 format: "13-10-2025"' in capsys.readouterr().out
    assert main(["prompts", "--show", "nope"]) == 2


def test_construction_prompts(capsys):
    """2026-11-17: the filter's questionnaire and the reader's instructions, shown from the code that sends them"""
    from messy_datetimes.rebuild.label import READING_PROMPT
    from messy_datetimes.rebuild.purity import QUESTIONNAIRE
    from messy_datetimes.verbs.prompts import construction
    assert construction("questionnaire") == (QUESTIONNAIRE, 'String (JSON-escaped): "{string}"')
    assert construction("reading", "5 mai 2023") == (READING_PROMPT, 'String (JSON-escaped): "5 mai 2023"')
    assert main(["prompts", "--show", "questionnaire"]) == 0
    out = capsys.readouterr().out
    assert QUESTIONNAIRE in out and "non_gregorian" in out and "verb pool" in out
    assert main(["prompts"]) == 0
    out = capsys.readouterr().out
    assert "questionnaire" in out and "reading" in out
    assert main(["prompts", "--show", "nonsense"]) == 2


def test_every_prompt_printed_verbatim(capsys):
    """2026-11-29: the plain verb prints every prompt (the paper's Table 9), the induction prompt and its repair turn too"""
    from messy_datetimes import induction
    assert main(["prompts"]) == 0
    out = capsys.readouterr().out
    for pid, p in load("prompts")["prompts"].items():
        assert f"=== {pid}: " in out and p["system"] in out, pid
    assert induction.TASK in out and "{traceback}" in out
    assert "direct1_conv_ambiguous" in out
