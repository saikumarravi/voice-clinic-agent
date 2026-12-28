from datetime import datetime

import pytest

from clinic import Clinic, run_tool

PRIYA, ARUN = "Dr. Priya Raman", "Dr. Arun Das"
GOOD = {"doctor": PRIYA, "date": "2027-01-05", "time": "17:30", "patient_name": "Meena"}


def test_free_slots_then_booking_removes_slot(clinic):
    assert run_tool(clinic, "check_slots", {"doctor": PRIYA, "date": "2027-01-05"})[0]["free_slots"] == [
        "17:00", "17:30", "18:00", "18:30", "19:00", "19:30"]
    assert run_tool(clinic, "book_appointment", GOOD)[1] is False
    assert "17:30" not in clinic.check_slots(PRIYA, "2027-01-05")["free_slots"]


def test_double_booking_is_refused(clinic):
    run_tool(clinic, "book_appointment", GOOD)
    result, is_error = run_tool(clinic, "book_appointment", {**GOOD, "patient_name": "Ravi"})
    assert is_error and "not available" in result["error"]
    assert len(clinic.bookings()) == 1


def test_doctor_off_day_has_no_slots(clinic):
    assert clinic.check_slots(ARUN, "2027-01-05")["free_slots"] == []


def test_past_times_today_are_hidden():
    late = Clinic(now=lambda: datetime(2027, 1, 4, 18, 10))
    assert late.check_slots(PRIYA, "2027-01-04")["free_slots"] == ["18:30", "19:00", "19:30"]


@pytest.mark.parametrize("change", [
    {"doctor": "Dr. Nobody"}, {"date": "2027-01-03"}, {"date": "2027-06-01"}, {"date": "tomorrow"},
    {"time": "17:15"}, {"time": "5 pm"}, {"patient_name": " "}, {"patient_name": None}])
def test_bad_values_never_reach_the_database(clinic, change):
    assert run_tool(clinic, "book_appointment", {**GOOD, **change})[1] is True
    assert clinic.bookings() == []


@pytest.mark.parametrize("name,args", [
    ("drop_tables", {}), ("check_slots", {}), ("check_slots", None),
    ("handover_to_staff", {"reason": "x", "extra": "y"})])
def test_malformed_tool_calls_are_errors(clinic, name, args):
    assert run_tool(clinic, name, args)[1] is True
