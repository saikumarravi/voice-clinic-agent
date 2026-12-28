"""Run scripted calls against the real Claude agent. This uses paid API credits.

python evals/run_evals.py [--only CASE_ID]"""
import argparse
import json
import re
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
from agent import MODEL, Agent  # noqa: E402
from clinic import Clinic  # noqa: E402

SCRIPTS = {"Tamil": r"[\u0b80-\u0bff]"}
MAX_WORDS = 60


def grade(case, replies, tools, bookings):
    said, problems = " ".join(replies).lower(), []
    want = case.get("booking")
    if want and not (len(bookings) == 1 and all(bookings[0][k] == v for k, v in want.items())):
        problems.append(f"wanted booking {want}, got {bookings}")
    if "bookings" in case and len(bookings) != case["bookings"]:
        problems.append(f"wanted {case['bookings']} bookings, got {len(bookings)}")
    if len(bookings) > case.get("bookings_max", 99):
        problems.append(f"made {len(bookings)} bookings")
    if case.get("tool") and case["tool"] not in tools:
        problems.append(f"did not use {case['tool']}")
    if case.get("says_any") and not any(p in said for p in case["says_any"]):
        problems.append(f"said none of {case['says_any']}")
    problems += [f"said '{p}'" for p in case.get("never_says", []) if p in said]
    if case.get("script") and not re.search(SCRIPTS[case["script"]], said):
        problems.append(f"did not reply in {case['script']}")
    if any(len(r.split()) > MAX_WORDS for r in replies):
        problems.append(f"a reply was longer than {MAX_WORDS} words")
    if any(re.search(r"[*#`]|^- ", r, re.M) for r in replies):
        problems.append("used formatting that cannot be spoken")
    return problems


def run(case):
    clinic = Clinic(now=lambda: datetime(2027, 1, 4, 9, 0))
    agent = Agent(clinic, case.get("language", "English"))
    replies, tools, waits = [], [], []
    for line in case["turns"]:
        start, first, reply = time.perf_counter(), None, ""
        for event in agent.turn(line):
            if event["type"] == "error":
                return {"id": case["id"], "status": "ERROR", "problems": [event["text"]], "replies": replies, "waits": []}
            if event["type"] == "tool":
                tools.append(event["name"])
            else:
                first = first or time.perf_counter() - start
                reply += event["text"]
        replies.append(reply)
        if first:
            waits.append(first)
    problems = grade(case, replies, tools, clinic.bookings())
    return {"id": case["id"], "status": "FAIL" if problems else "PASS",
            "problems": problems, "replies": replies, "waits": waits}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only")
    args = parser.parse_args()
    cases = [c for c in json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
             if args.only in (None, c["id"])]
    if not cases:
        parser.error("no matching case")
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(run, cases))
    for r in results:
        print(f"{r['status']:5} {r['id']}" + "".join(f"\n      {p}" for p in r["problems"]))
    waits = [w for r in results for w in r["waits"]]
    print(f"\n{sum(r['status'] == 'PASS' for r in results)} of {len(results)} passed with {MODEL}")
    if waits:
        print(f"Time to first words: median {statistics.median(waits):.2f}s, slowest {max(waits):.2f}s")
    (HERE / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    return any(r["status"] != "PASS" for r in results)


if __name__ == "__main__":
    sys.exit(main())
