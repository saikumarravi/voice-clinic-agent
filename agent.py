"""The Claude-powered receptionist: a streaming tool loop that can be interrupted.

`turn()` is a generator of events, so speech can start on the first sentence.
Closing the generator early (the caller interrupted) keeps the history valid.
"""
import json
import os

import anthropic

from clinic import ADDRESS, CLINIC, DOCTORS, TOOLS, run_tool

MODEL = os.environ.get("VOICE_MODEL", "claude-opus-5-6")
MAX_TOOL_ROUNDS = 5
SORRY = "Sorry, I'm having trouble right now. Please call again in a few minutes."
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _hour(h):
    return f"{(h - 1) % 12 + 1} {'am' if h < 12 else 'pm'}"


def system_prompt(now, language):
    doctors = "\n".join(
        f"- {name}, {d['role']}: {', '.join(WEEKDAYS[i] for i in d['days'])}, "
        f"{_hour(d['start'])} to {_hour(d['end'])}, fee {d['fee']} rupees"
        for name, d in DOCTORS.items())
    return f"""You are the phone receptionist for {CLINIC}, {ADDRESS}.
Now: {WEEKDAYS[now.weekday()]}, {now:%Y-%m-%d %H:%M}.

Doctors:
{doctors}

Your words are read aloud on a live call, so:
- Reply in one or two short sentences and ask one question at a time.
- Use plain spoken words, with no lists, symbols or formatting. Say "five thirty pm", not "17:30".
- The caller chose {language}. Reply in that language, and if they switch or mix languages, follow them.
- Their words come from speech recognition and may contain mistakes. Confirm the name if it is unclear.

Booking: offer at most three free times, taken only from check_slots. Before you book, make sure the caller has agreed to the doctor, day and time. Say it is booked only after book_appointment succeeds.

You know only what is written here and what the tools return. If you don't know something, say so and offer to pass it to staff. Do not give medical advice. If it may be an emergency, tell the caller to call 108 now, and use handover_to_staff."""


class Agent:
    def __init__(self, clinic, language="English", client=None):
        self.clinic = clinic
        self.client = client or anthropic.Anthropic(timeout=30.0, max_retries=1)
        self.system = system_prompt(clinic.now(), language)
        self.messages = []  # append-only

    def _has_credentials(self):
        c = self.client
        return any(getattr(c, name, None) for name in ("api_key", "auth_token", "credentials"))

    def turn(self, text, heard=None):
        """Yield {"type": "text" | "tool" | "error", ...}. `heard` is what was spoken
        before the caller interrupted the previous reply."""
        if heard is not None:
            text = f"[Caller interrupted your last reply after hearing: \"{heard}\"]\n{text}"
        self.messages.append({"role": "user", "content": text})
        if not self._has_credentials():
            yield {"type": "error", "text": "Not signed in to Claude. Run `ant auth login` or set ANTHROPIC_API_KEY."}
            return
        try:
            for _ in range(MAX_TOOL_ROUNDS):
                reply = yield from self._stream_reply()
                if reply.stop_reason != "tool_use":
                    if reply.stop_reason != "end_turn":
                        yield {"type": "text", "text": SORRY}
                    return
                results, events = [], []
                for block in reply.content:
                    if block.type != "tool_use":
                        continue
                    result, is_error = run_tool(self.clinic, block.name, block.input)
                    results.append({"type": "tool_result", "tool_use_id": block.id,
                                    "content": json.dumps(result), "is_error": is_error})
                    events.append({"type": "tool", "name": block.name, "input": block.input,
                                   "result": result, "is_error": is_error})
                # Save the call and its results together, before yielding anything:
                # an interruption must never leave a tool call without a result.
                self.messages += [{"role": "assistant", "content": reply.content},
                                  {"role": "user", "content": results}]
                yield from events
            yield {"type": "text", "text": SORRY}
        except anthropic.AuthenticationError:
            yield {"type": "error", "text": "Claude rejected the sign-in. Check your API key."}
        except anthropic.RateLimitError:
            yield {"type": "error", "text": "The Claude rate limit was reached. Try again shortly."}
        except anthropic.APIStatusError as exc:
            yield {"type": "error", "text": f"Claude API error ({exc.status_code})."}
        except anthropic.APIConnectionError:
            yield {"type": "error", "text": "Could not reach the Claude API."}

    def _stream_reply(self):
        spoken = []
        finished = False
        try:
            with self.client.beta.messages.stream(
                model=MODEL, max_tokens=8000, system=self.system, tools=TOOLS,
                messages=self.messages, output_config={"effort": "low"},
                cache_control={"type": "ephemeral"},
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            ) as stream:
                for event in stream:
                    if event.type == "text":
                        spoken.append(event.text)
                        yield {"type": "text", "text": event.text}
                reply = stream.get_final_message()
            finished = True
        finally:
            # Interrupted or failed midway: remember only what was generated.
            if not finished and "".join(spoken).strip():
                self.messages.append({"role": "assistant", "content": "".join(spoken).rstrip()})
        if reply.stop_reason != "tool_use" and "".join(spoken).strip():
            keep = reply.content if reply.stop_reason == "end_turn" else "".join(spoken).rstrip()
            self.messages.append({"role": "assistant", "content": keep})
        return reply
