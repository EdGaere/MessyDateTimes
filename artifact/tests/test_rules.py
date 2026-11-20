"""
Tests of the rules over the readings and the exclusions (messy_datetimes.rules): one example of each, the examples of
the release README and the paper's Section 3.2.

    pytest tests/test_rules.py
"""
from pytest import mark

from messy_datetimes.rules import (ambiguous_order, ambiguous_triple, convention, exclusion, is_sentinel,
                                   midnight_offset_cut, placeholder, system_input)


@mark.parametrize("value, expected", [
      ("  2024-10-30 ", "2024-10-30")
    , ("\\n2024-10-30\\t", "2024-10-30")                  # literal escapes at either end
    , (" 2024-10-30　", "2024-10-30")             # Unicode spaces
    , ("2024 - 10", "2024 - 10")                           # inner spaces stay
])
def test_system_input(value, expected):
    assert system_input(value) == expected


def test_midnight_offset_cut():
    assert midnight_offset_cut("Thu, 19 Dec 2019GMT", "2019-12-19T00:00:00+00:00") == "2019-12-19"
    assert midnight_offset_cut("2019-12-19 00:00 GMT", "2019-12-19T00:00:00+00:00") is None    # a clock time is written
    assert midnight_offset_cut("Thu, 19 Dec 2019GMT", "2019-12-19T10:00:00+00:00") is None


@mark.parametrize("s, label, expected", [
      ("2024-11-1T04-04-00-00", "NONE", ("hour twice", "2024-11-01T04:04:00+00:00"))
    , ("2024-10-24T10:00Z-5", "NONE", ("Z before an offset", "2024-10-24T10:00:00-05:00"))
    , ("2021-0420", "NONE", ("hyphen missing", "2021-04-20"))
    , ("2024-11-23CET00:Nov", "2024-11-23T00:00:00+01:00", ("month for minutes", "2024-11-23"))
    , ("2000-02-03T00:10:00--500", "NONE", ("doubled sign", "2000-02-03T00:10:00-05:00"))
    , ("14 Οκτωβρίου 2019 10:58 ΠΜ", "2019-10-14T22:58:00", ("Greek AM/PM", "2019-10-14T10:58:00"))
    , ("čec 04, 2024", "2024-12-04", ("Czech month", "2024-07-04"))
])
def test_convention(s, label, expected):
    assert convention(s, label) == expected
    assert convention(s, expected[1]) is None             # a label that follows the convention stays


def test_convention_leaves_other_strings():
    assert convention("2024-10-30", "2024-10-30") is None
    assert convention("2021-1320", "NONE") is None         # no valid month: no hyphen repair


@mark.parametrize("s, expected", [
      ("24.3.15", True)                                     # 2024-03-15, 2015-03-24, 2015-24-03 (invalid)
    , ("31.12.99", False)                                   # only day first is valid (no month 31, no day 99)
    , ("2024-03-15", False)
])
def test_ambiguous_order(s, expected):
    assert ambiguous_order(s) is expected


def test_ambiguous_triple():
    assert ambiguous_triple("09. 06. 2019")
    assert not ambiguous_triple("31 12 2019")
    assert not ambiguous_triple("thg 10 05 2019")           # a marked month
    assert not ambiguous_triple("Jue, 10/10/24")            # Thursday: only 2024-10-10 fits


@mark.parametrize("s, expected", [
      ("1/1/0001 12:00:00 AM", True)
    , ("30/11/-0001", True)
    , ("0000-00-00 00:00:00", True)
    , ("01/01/1970", True)
    , ("1-1-1900 00:00:00", True)
    , ("12/31/9999", True)
    , ("01/01/2025", False)
    , ("1970-05-04", False)
])
def test_is_sentinel(s, expected):
    assert is_sentinel(s) is expected


def test_placeholder():
    assert placeholder("-0001-11-30")
    assert placeholder("2000-09-31")
    assert placeholder("2024-01-29T34:00:00")
    assert not placeholder("NONE")
    assert not placeholder("2024-01-29T23:00:00")


def test_exclusion_order():
    assert exclusion("x", None, "f") == "unlabelled"
    assert exclusion("01/01/1970", "1970-01-01", "f") == "sentinel"
    assert exclusion("31.09.00", "2000-09-31", "f") == "placeholder"
    assert exclusion("24.3.15", "2024-03-15", "f") == "order_ambiguous"
    assert exclusion("2024-10-30T10:00:00Z", "2024-10-30T10:00:00+00:00", "CLEAN ISO VARIANT (out of scope)") == "clean_iso"
    assert exclusion("30 Oct 2024", "2024-10-30", "f") is None


def test_bare_time():
    from messy_datetimes.rules import bare_time
    for s in ["14:01", "晚上7:49", "۱۰:۳۵", "4 PM", "15:00 Uhr", "14.00 Uhr", "16:00:00-04:00", "16:00:00 -0500",
              "T08:30:00Z", "12:30h", "11;00", "9:30 AM PDT"]:
        assert bare_time(s), s
    for s in ["2024-10-30", "Oct 3, 14:00", "12/2020", "May-2023", "jeudi 10 octobre", "2024-10-30CET00:Oct",
              "01.10.2024: 19:26", "14.10.2024", "Jue-08-24 12:02 pm", "-03-17T16:56:22Z", "1750s"]:
        assert not bare_time(s), s
