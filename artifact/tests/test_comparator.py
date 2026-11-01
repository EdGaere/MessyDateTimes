"""
Tests of the paper's comparator (messy_datetimes.comparator), the method iso8601-regex-n-tz of the authors' evaluation
code: the 15 tests it was built with, less the parity with its predecessor iso8601-regex-n (not part of the container).

    pytest tests/test_comparator.py
"""
from datetime import datetime, timedelta

from hypothesis import given, settings, strategies as st
from pytest import mark, raises

from messy_datetimes.comparator import NONE as ISO8601_ABSTAIN, compare_details

TZ = compare_details


def tz(target : str, output) -> bool:
    """
    :param target: target ISO-8601 string or ISO8601_ABSTAIN
    :param output: model output or parser prediction (None = no answer)
    :return: the iso8601-regex-n-tz verdict
    """
    return TZ(target, output)[0]


# ---------------------------------------------------------------------------
# naive targets: wall clock
# ---------------------------------------------------------------------------

@mark.parametrize("output, expected", [
      ("2026-05-06T23:59:59", True)
    , ("2026-05-06 23:59:59", True)
    , ("2026-5-6T23:59:59", True)                         # missing zero padding
    , ("The answer is 2026-05-06T23:59:59.", True)        # trailing punctuation
    , ("2026-05-06T23:59:59+02:00", True)                 # offset ignored for a naive target
    , ("2026-05-06T23:59:59.5", True)                     # fraction ignored for a target without one
    , ("2026-05-07T23:59:59 or 2026-05-06T23:59:59", True) # any candidate
    , ("02026-05-06T23:59:59", True)                      # year embedded in a longer digit run
    , ("2026-05-06T23:59:58", False)
    , ("2026-05-06", False)
    , ("no datetime here", False)
])
def test_naive_target(output : str, expected : bool):
    assert tz("2026-05-06T23:59:59", output) is expected


def test_date_only_target_is_midnight():
    # date-only inputs carry a midnight target (decision A, 2026-10-18)
    assert tz("2023-06-27T00:00:00", "2023-06-27T00:00:00")
    assert tz("2023-06-27T00:00:00", "2023-06-27")
    assert not tz("2023-06-27T00:00:00", "2023-06-27T02:00:00")   # the invented hour seen in the wild run


# ---------------------------------------------------------------------------
# targets with a UTC offset: compared as instants
# ---------------------------------------------------------------------------

@mark.parametrize("output, expected", [
      ("2022-01-11T23:21:22+05:30", True)
    , ("2022-01-11T23:21:22+0530", True)                  # basic-format offset
    , ("2022-01-11T23:21:22 +05:30", True)                # space before the offset
    , ("2022-01-11T17:51:22Z", True)                      # same instant in UTC
    , ("2022-01-11T17:51:22+00:00", True)
    , ("2022-01-11T18:51:22+01:00", True)                 # same instant, another offset
    , ("2022-01-11T23:21:22", False)                      # naive: the instant is lost
    , ("2022-01-11T23:21:22+00:00", False)                # wall clock right, offset wrong
    , ("2022-01-11T23:21:22-05:30", False)                # sign wrong
    , ("2530-01-11T23:21:22", False)                      # the offset written into the year (wild run)
    , ("2022-01-11T23:21:22 or 2022-01-11T17:51:22Z", True)
])
def test_offset_target(output : str, expected : bool):
    assert tz("2022-01-11T23:21:22+05:30", output) is expected


def test_offset_target_hour_only_offset():
    assert tz("2022-01-11T23:21:22-03:00", "2022-01-11T23:21:22-03")
    assert tz("2022-01-11T23:21:22Z", "2022-01-11T23:21:22+00:00")


def test_offset_target_across_midnight():
    # a negative offset moves the instant into the next UTC day
    assert tz("2020-12-31T22:00:00-05:00", "2021-01-01T03:00:00Z")
    assert not tz("2020-12-31T22:00:00-05:00", "2020-12-31T03:00:00Z")


@settings(max_examples=300, deadline=None)
@given(dt=st.datetimes(min_value=datetime(1001, 1, 1), max_value=datetime(9998, 12, 31))
     , minutes=st.integers(min_value=-14 * 60, max_value=14 * 60).map(lambda m: m - m % 15)
     , minutes2=st.integers(min_value=-14 * 60, max_value=14 * 60).map(lambda m: m - m % 15))
def test_offset_instant_property(dt, minutes, minutes2):
    """the same instant written with any two offsets is equal; shifting the wall clock by one second is not"""
    def render(d : datetime, m : int) -> str:
        sign = "-" if m < 0 else "+"
        return d.replace(microsecond=0).isoformat() + f"{sign}{abs(m) // 60:02d}:{abs(m) % 60:02d}"
    target = render(dt, minutes)
    same_instant = dt + timedelta(minutes=minutes2 - minutes)
    assert tz(target, render(same_instant, minutes2))
    assert not tz(target, render(same_instant + timedelta(seconds=1), minutes2))


# ---------------------------------------------------------------------------
# targets with a fraction: microseconds compared exactly, as displayed
# ---------------------------------------------------------------------------

@mark.parametrize("output, expected", [
      ("2706-02-16T19:32:47.72", True)
    , ("2706-02-16T19:32:47.720000", True)
    , ("2706-02-16T19:32:47,72", True)                    # comma decimal sign (ISO 8601 allows it)
    , ("2706-02-16T19:32:47.721", False)                  # a digit the input does not show
    , ("2706-02-16T19:32:47.7", False)
    , ("2706-02-16T19:32:47", False)                      # fraction dropped
])
def test_fraction_target(output : str, expected : bool):
    assert tz("2706-02-16T19:32:47.720000", output) is expected


def test_fraction_and_offset_target():
    target = "8977-08-06T08:44:14.610000+00:00"
    assert tz(target, "8977-08-06T08:44:14.61Z")
    assert tz(target, "8977-08-06T10:44:14.610+02:00")
    assert not tz(target, "8977-08-06T08:44:14.61")
    assert not tz(target, "8977-08-06T08:44:14Z")


# ---------------------------------------------------------------------------
# abstention
# ---------------------------------------------------------------------------

@mark.parametrize("output, expected", [
      (None, True)                                        # parser: no answer
    , ("", True)
    , ("NONE", True)
    , ("The string has no day, so no datetime can be given.", True)
    , ("2018-12-01T00:00:00", False)                      # a day was invented
    , ("2018-12-18", False)                               # the run date's day (dateparser, dateutil)
])
def test_abstain_target(output, expected : bool):
    assert tz(ISO8601_ABSTAIN, output) is expected


def test_none_output_for_a_datetime_target():
    assert tz("2022-01-11T23:21:22", None) is False


# ---------------------------------------------------------------------------
# invalid candidates and invalid targets
# ---------------------------------------------------------------------------

def test_invalid_candidate_is_skipped_and_recorded():
    ok, details = TZ("2024-02-28T10:00:00", "2024-02-30T10:00:00 then 2024-02-28T10:00:00")
    assert ok
    assert len(details["invalid"]) == 1 and details["invalid"][0].startswith("2024-02-30T10:00:00")


def test_only_invalid_candidates():
    ok, details = TZ("2024-02-28T10:00:00", "2024-02-28T24:00:00")
    assert not ok
    assert len(details["invalid"]) == 1


def test_invalid_target_raises():
    with raises(ValueError, match="is not an ISO-8601 string"):
        TZ("May 6th 2026", "2026-05-06T00:00:00")
    with raises(ValueError, match="month must be in 1..12"):
        TZ("2026-13-06T00:00:00", "2026-05-06T00:00:00")


def test_details_rhs_is_the_matching_candidate():
    ok, details = TZ("2022-01-11T23:21:22+05:30", "first 2022-01-11T23:21:22, then 2022-01-11T17:51:22Z")
    assert ok
    assert details["rhs"] == "2022-01-11T17:51:22Z"
    assert details["num_matches"] == 2
