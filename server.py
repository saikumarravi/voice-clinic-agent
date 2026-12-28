"""Local web server: python server.py [--practice]"""
import argparse
import json
import secrets
import threading
import time
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from agent import Agent
from clinic import Clinic
from practice import PracticeAgent

PAGE = Path(__file__).parent / "static" / "index.html"
LANGUAGES = {"en-IN": "English", "ta-IN": "Tamil", "te-IN": "Telugu", "hi-IN": "Hindi"}
MAX_CALLS = 50


class Call:
    def __init__(self, agent):
        self.agent, self.lock, self.latest = agent, threading.Lock(), 0


def make_handler(clinic, practice):
    calls = OrderedDict()
    calls_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep caller speech out of the logs
            pass

        def _send(self, status, body, content_type="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/":
                self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/api/state":
                self._send(200, {"practice": practice, "bookings": clinic.bookings(),
                                 "handovers": clinic.handovers()})
            else:
                self._send(404, {"error": "Not found"})

        def do_POST(self):
            # Requiring JSON stops other websites from posting here without a CORS check.
            if self.headers.get("Content-Type") != "application/json":
                return self._send(415, {"error": "Send JSON"})
            try:
                size = int(self.headers.get("Content-Length", 0))
                if size > 20_000:
                    return self._send(413, {"error": "Too large"})
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict):
                    raise ValueError
            except ValueError:
                return self._send(400, {"error": "Invalid JSON"})
            if self.path == "/api/call":
                return self._start_call(body)
            if self.path == "/api/turn":
                return self._turn(body)
            self._send(404, {"error": "Not found"})

        def _start_call(self, body):
            language = LANGUAGES.get(body.get("language"))
            if not language:
                return self._send(400, {"error": "Unsupported language"})
            agent = PracticeAgent(clinic) if practice else Agent(clinic, language)
            call_id = secrets.token_urlsafe(12)
            with calls_lock:
                calls[call_id] = Call(agent)
                while len(calls) > MAX_CALLS:
                    calls.popitem(last=False)
            self._send(200, {"call_id": call_id})

        def _turn(self, body):
            with calls_lock:
                call = calls.get(body.get("call_id"))
            text, heard = body.get("text"), body.get("heard")
            if call is None:
                return self._send(404, {"error": "Call not found"})
            if not isinstance(text, str) or not text.strip() or len(text) > 2000 \
                    or not (heard is None or isinstance(heard, str)):
                return self._send(400, {"error": "Invalid text"})
            started = time.perf_counter()
            with calls_lock:
                call.latest += 1
                turn_no = call.latest  # a newer turn makes an older one stop
            with call.lock:
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                events = call.agent.turn(text.strip(), heard)
                first = None
                try:
                    for event in events:
                        if call.latest != turn_no:
                            break
                        if event["type"] == "text" and first is None:
                            first = round((time.perf_counter() - started) * 1000)
                        self._line(event)
                    else:
                        self._line({"type": "done", "first_text_ms": first})
                except (BrokenPipeError, ConnectionResetError):
                    pass  # the caller interrupted or hung up
                finally:
                    events.close()

        def _line(self, event):
            self.wfile.write(json.dumps(event).encode() + b"\n")
            self.wfile.flush()

    return Handler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--practice", action="store_true", help="scripted replies, no API key")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    handler = make_handler(Clinic("clinic.db"), args.practice)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    print(f"Open http://localhost:{args.port} in Chrome ({'practice mode' if args.practice else 'Claude'})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
