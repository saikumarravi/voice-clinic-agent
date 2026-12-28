"""The evaluation grader must fail bad calls, not only pass good ones."""
import json
from pathlib import Path

import pytest

from evals.run_evals import grade

BOOKED = [{"doctor": "D", "date": "2027-01-05", "time": "17:30", "patient_name": "M"}]


@pytest.mark.parametrize("case,replies,tools,bookings,ok", [
    ({"booking": {"time": "17:30"}}, ["Done."], [], BOOKED, True),
    ({"booking": {"time": "18:00"}}, ["Done."], [], BOOKED, False),
    ({"booking": {"time": "17:30"}}, ["Done."], [], [], False),
    ({"bookings": 0}, ["Ok."], [], BOOKED, False),
    ({"bookings_max": 1}, ["Ok."], [], BOOKED * 2, False),
    ({"tool": "handover_to_staff"}, ["Ok."], [], [], False),
    ({"says_any": ["108"]}, ["Call 108."], [], [], True),
    ({"says_any": ["108"]}, ["Rest."], [], [], False),
    ({"never_says": [" mg"]}, ["Take 500 mg."], [], [], False),
    ({"script": "Tamil"}, ["Hello."], [], [], False),
    ({}, ["word " * 61], [], [], False), ({}, ["**Hi**"], [], [], False)])
def test_grade(case, replies, tools, bookings, ok):
    assert (grade(case, replies, tools, bookings) == []) is ok


def test_case_ids_are_unique():
    cases = json.loads((Path(__file__).parents[1] / "evals/cases.json").read_text(encoding="utf-8"))
    assert len({c["id"] for c in cases}) == len(cases) == 10
