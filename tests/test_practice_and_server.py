import http.client
import json
import threading
from http.server import ThreadingHTTPServer

import pytest

from practice import PracticeAgent
from server import make_handler


def say(agent, text):
    return " ".join(e["text"] for e in agent.turn(text) if e["type"] == "text")


def test_practice_booking(clinic):
    agent = PracticeAgent(clinic)
    assert "general physician or the dentist" in say(agent, "Hello")
    assert "Which day" in say(agent, "I have a fever")
    assert "5 pm" in say(agent, "tomorrow please")
    assert "patient's name" in say(agent, "5:30 pm")
    assert "Meena Kumar is booked" in say(agent, "Meena Kumar")
    assert clinic.bookings() == [{"doctor": "Dr. Priya Raman", "date": "2027-01-05",
                                  "time": "17:30", "patient_name": "Meena Kumar"}]


def test_practice_emergency(clinic):
    assert "108" in say(PracticeAgent(clinic), "my father has chest pain")
    assert len(clinic.handovers()) == 1


@pytest.fixture
def post(clinic):
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(clinic, practice=True))
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def request(path, body, content_type="application/json"):
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        conn.request("POST", path, body if isinstance(body, str) else json.dumps(body), {"Content-Type": content_type})
        res = conn.getresponse()
        data = res.read().decode()
        conn.close()
        return res.status, data

    yield request
    server.shutdown()
    server.server_close()


def test_turn_is_streamed_as_json_lines(post):
    call_id = json.loads(post("/api/call", {"language": "en-IN"})[1])["call_id"]
    status, data = post("/api/turn", {"call_id": call_id, "text": "hello"})
    events = [json.loads(line) for line in data.splitlines()]
    assert status == 200 and [e["type"] for e in events] == ["text", "done"]
    assert events[-1]["first_text_ms"] >= 0


@pytest.mark.parametrize("path,body,content_type,status", [
    ("/api/call", {"language": "en-IN"}, "text/plain", 415), ("/api/call", {"language": "xx"}, "application/json", 400),
    ("/api/call", "not json", "application/json", 400), ("/api/call", "[]", "application/json", 400),
    ("/api/turn", {"call_id": "nope", "text": "hi"}, "application/json", 404)])
def test_bad_requests(post, path, body, content_type, status):
    assert post(path, body, content_type)[0] == status
