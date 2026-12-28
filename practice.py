"""Practice mode: a fixed English script with no AI and no API key.

It uses the same clinic tools and the same events as the real agent, so the
speech, interruption and timing features can be tried for free."""
import re
from datetime import timedelta

from agent import WEEKDAYS
from clinic import run_tool

EMERGENCY = re.compile(r"chest pain|can'?t breathe|unconscious|bleeding|emergency", re.I)
PERSON = re.compile(r"\b(human|person|staff|complain\w*|cancel|change)\b", re.I)


def spoken_time(value):
    hour, minute = map(int, value.split(":"))
    return f"{(hour - 1) % 12 + 1}{' 30' if minute else ''} {'am' if hour < 12 else 'pm'}"


class PracticeAgent:
    def __init__(self, clinic):
        self.clinic = clinic
        self.slots = {}
        self.asked = None

    def _read(self, text):
        low = text.lower()
        if re.search(r"tooth|teeth|dent|arun", low):
            self.slots["doctor"] = "Dr. Arun Das"
        elif re.search(r"fever|cold|cough|general|physician|priya", low):
            self.slots["doctor"] = "Dr. Priya Raman"
        today = self.clinic.now().date()
        if "tomorrow" in low:
            self.slots["date"] = (today + timedelta(days=1)).isoformat()
        elif "today" in low:
            self.slots["date"] = today.isoformat()
        else:
            for i, day in enumerate(WEEKDAYS):
                if day.lower() in low:
                    self.slots["date"] = (today + timedelta(days=(i - today.weekday()) % 7 or 7)).isoformat()
        at = re.search(r"\b(\d{1,2})(?::| )?(30|00)?\s*([ap])\.?\s?m", low)
        if at:
            hour = int(at[1]) % 12 + (12 if at[3] == "p" else 0)
            self.slots["time"] = f"{hour:02}:{at[2] or '00'}"
        name = re.search(r"(?:name is|this is|i am|i'm)\s+([a-z]+(?: [a-z]+)?)", low)
        if name or self.asked == "name":
            self.slots["patient_name"] = (name[1] if name else re.sub(r"[^\w ]", "", text)).strip().title()

    def _tool(self, name, **args):
        result, is_error = run_tool(self.clinic, name, args)
        return result, {"type": "tool", "name": name, "input": args,
                        "result": result, "is_error": is_error}

    def turn(self, text, heard=None):
        say = lambda t: {"type": "text", "text": t}
        if EMERGENCY.search(text):
            _, event = self._tool("handover_to_staff", reason=text)
            yield event
            yield say("This may be an emergency. Please call 108 now. I am also alerting our staff.")
            return
        if PERSON.search(text):
            _, event = self._tool("handover_to_staff", reason=text)
            yield event
            yield say("I will ask a staff member to call you back.")
            return
        self._read(text)
        self.asked = None
        s = self.slots
        if "doctor" not in s:
            yield say("Welcome to Lakeside Clinic. Would you like the general physician or the dentist?")
            return
        if "date" not in s:
            yield say(f"Sure, {s['doctor']}. Which day would you like?")
            return
        result, event = self._tool("check_slots", doctor=s["doctor"], date=s["date"])
        yield event
        free = result.get("free_slots", [])
        if not free:
            del s["date"]
            yield say("There are no free times on that day. Which other day suits you?")
        elif s.get("time") not in free:
            wanted = s.pop("time", None)
            options = ", ".join(spoken_time(t) for t in free[:3])
            yield say(("That time is not available. " if wanted else "") +
                      f"I have {options}. Which one would you like?")
        elif "patient_name" not in s:
            self.asked = "name"
            yield say(f"{spoken_time(s['time'])} is free. What is the patient's name?")
        else:
            result, event = self._tool("book_appointment", **s)
            yield event
            if event["is_error"]:
                yield say(result["error"])
                return
            yield say(f"Done. {s['patient_name']} is booked with {s['doctor']} at "
                      f"{spoken_time(s['time'])}. Thank you for calling.")
            self.slots = {}
