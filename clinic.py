"""Clinic data and the tools the agent may use. All validation happens here,
so a wrong or invented value from the model can never reach the database."""
import sqlite3
import threading
from datetime import date, datetime, timedelta

CLINIC = "Lakeside Clinic"
ADDRESS = "12 Lake Road, Vellore"
MAX_DAYS_AHEAD = 30
DOCTORS = {
    "Dr. Priya Raman": {"role": "general physician", "days": [0, 1, 2, 3, 4, 5],
                        "start": 17, "end": 20, "fee": 400},
    "Dr. Arun Das": {"role": "dentist", "days": [0, 2, 4], "start": 10, "end": 13, "fee": 600},
}


class ToolError(ValueError):
    """A problem the agent should explain to the caller."""


class Clinic:
    def __init__(self, db_path=":memory:", now=datetime.now):
        self.now = now
        self._lock = threading.Lock()
        self._db = sqlite3.connect(db_path, check_same_thread=False)
        self._db.executescript("""
            CREATE TABLE IF NOT EXISTS bookings (
              id INTEGER PRIMARY KEY, doctor TEXT NOT NULL, date TEXT NOT NULL,
              time TEXT NOT NULL, patient_name TEXT NOT NULL, UNIQUE (doctor, date, time));
            CREATE TABLE IF NOT EXISTS handovers (id INTEGER PRIMARY KEY, reason TEXT NOT NULL);""")

    def _all_slots(self, doctor, day_text):
        if doctor not in DOCTORS:
            raise ToolError(f"Unknown doctor. Choose from: {', '.join(DOCTORS)}")
        try:
            day = date.fromisoformat(day_text)
        except (TypeError, ValueError):
            raise ToolError("Date must be YYYY-MM-DD")
        now = self.now()
        if day < now.date():
            raise ToolError("That date is in the past")
        if day > now.date() + timedelta(days=MAX_DAYS_AHEAD):
            raise ToolError(f"Bookings open only {MAX_DAYS_AHEAD} days ahead")
        info = DOCTORS[doctor]
        if day.weekday() not in info["days"]:
            return []
        slots = [f"{h:02}:{m:02}" for h in range(info["start"], info["end"]) for m in (0, 30)]
        return [s for s in slots if day > now.date() or s > now.strftime("%H:%M")]

    def _free(self, doctor, day):
        slots = self._all_slots(doctor, day)
        taken = {r[0] for r in self._db.execute(
            "SELECT time FROM bookings WHERE doctor=? AND date=?", (doctor, day))}
        return [s for s in slots if s not in taken]

    def check_slots(self, doctor, date):
        with self._lock:
            free = self._free(doctor, date)
        return {"doctor": doctor, "date": date, "free_slots": free}

    def book_appointment(self, doctor, date, time, patient_name):
        name = patient_name.strip()
        if not 1 < len(name) <= 80:
            raise ToolError("Ask for the patient's name")
        with self._lock:
            free = self._free(doctor, date)
            if time not in free:
                raise ToolError(f"{time} is not available. Free slots: {', '.join(free) or 'none'}")
            with self._db:
                cur = self._db.execute(
                    "INSERT INTO bookings (doctor, date, time, patient_name) VALUES (?,?,?,?)",
                    (doctor, date, time, name))
        return {"booked": True, "reference": cur.lastrowid, "doctor": doctor,
                "date": date, "time": time, "patient_name": name}

    def handover_to_staff(self, reason):
        with self._lock, self._db:
            self._db.execute("INSERT INTO handovers (reason) VALUES (?)", (reason[:300],))
        return {"handed_over": True}

    def bookings(self):
        with self._lock:
            rows = self._db.execute(
                "SELECT doctor, date, time, patient_name FROM bookings ORDER BY date, time").fetchall()
        return [dict(zip(("doctor", "date", "time", "patient_name"), r)) for r in rows]

    def handovers(self):
        with self._lock:
            return [r[0] for r in self._db.execute("SELECT reason FROM handovers ORDER BY id")]


def _tool(name, description, **props):
    return {"name": name, "description": description, "eager_input_streaming": True,
            "input_schema": {"type": "object", "properties": props,
                             "required": list(props), "additionalProperties": False}}


_doctor = {"type": "string", "enum": list(DOCTORS)}
_date = {"type": "string", "description": "YYYY-MM-DD"}
TOOLS = [
    _tool("check_slots", "List a doctor's free appointment times on one date.",
          doctor=_doctor, date=_date),
    _tool("book_appointment",
          "Book a free slot. Call only after the caller has agreed to this doctor, date and time "
          "and has given the patient's name.",
          doctor=_doctor, date=_date, time={"type": "string", "description": "24-hour HH:MM"},
          patient_name={"type": "string"}),
    _tool("handover_to_staff",
          "Ask a staff member to take over: emergencies, medical questions, complaints, changes to "
          "an existing booking, or when the caller asks for a person.",
          reason={"type": "string"}),
]


def run_tool(clinic, name, args):
    """Return (result, is_error). Checks argument names and types before running anything."""
    spec = next((t for t in TOOLS if t["name"] == name), None)
    if spec is None:
        return {"error": f"Unknown tool {name}"}, True
    if not isinstance(args, dict) or set(args) != set(spec["input_schema"]["required"]) \
            or not all(isinstance(v, str) for v in args.values()):
        return {"error": "Arguments are missing or have the wrong type"}, True
    try:
        return getattr(clinic, name)(**args), False
    except ToolError as exc:
        return {"error": str(exc)}, True
