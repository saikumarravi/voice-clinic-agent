"""Tests the tool loop with a fake Claude client. No API calls are made."""
from types import SimpleNamespace as NS

from agent import SORRY, Agent, system_prompt


class FakeStream:
    def __init__(self, texts, final):
        self.texts, self.final, self.closed = texts, final, False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True

    def __iter__(self):
        return (NS(type="text", text=t) for t in self.texts)

    def get_final_message(self):
        return self.final


class FakeClient:
    api_key = "fake"

    def __init__(self, *streams):
        self.streams, self.sent = list(streams), []
        self.beta = NS(messages=NS(stream=self._stream))

    def _stream(self, **kwargs):
        self.sent.append([dict(m) for m in kwargs["messages"]])
        return self.streams.pop(0)


def text(*parts, stop="end_turn"):
    return FakeStream(parts, NS(stop_reason=stop, content=[NS(type="text", text="".join(parts))]))


def tool(name, stop="tool_use", **args):
    return FakeStream([], NS(stop_reason=stop, content=[NS(type="tool_use", id="t1", name=name, input=args)]))


def make(clinic, *streams):
    client = FakeClient(*streams)
    return Agent(clinic, client=client), client


def test_text_is_streamed_in_pieces(clinic):
    agent, _ = make(clinic, text("Hello. ", "How can I help?"))
    assert [e["text"] for e in agent.turn("Hi")] == ["Hello. ", "How can I help?"]
    assert [m["role"] for m in agent.messages] == ["user", "assistant"]


def test_tool_runs_and_result_goes_back(clinic):
    agent, client = make(clinic, tool("check_slots", doctor="Dr. Priya Raman", date="2027-01-05"), text("Five pm is free."))
    assert [e["type"] for e in agent.turn("Slots?")] == ["tool", "text"]
    result = client.sent[1][-1]["content"][0]
    assert result["tool_use_id"] == "t1" and "17:00" in result["content"] and not result["is_error"]


def test_interrupting_mid_reply_keeps_only_generated_text(clinic):
    stream = text("We are open. ", "Never said.")
    agent, _ = make(clinic, stream, text("Sure."))
    events = agent.turn("Hours?")
    next(events)
    events.close()
    assert stream.closed
    assert agent.messages[-1] == {"role": "assistant", "content": "We are open."}
    list(agent.turn("Book instead", heard="We are"))
    assert 'after hearing: "We are"' in agent.messages[2]["content"]


def test_interrupting_after_a_tool_keeps_call_and_result_together(clinic):
    agent, _ = make(clinic, tool("handover_to_staff", reason="wants a person"))
    events = agent.turn("Person please")
    next(events)
    events.close()
    assert [m["role"] for m in agent.messages] == ["user", "assistant", "user"]
    assert agent.messages[-1]["content"][0]["type"] == "tool_result"


def test_cut_off_tool_call_is_never_run(clinic):
    agent, _ = make(clinic, tool("book_appointment", stop="max_tokens", doctor="Dr. Priya Raman",
                                 date="2027-01-05", time="17:00", patient_name="Me"))
    assert list(agent.turn("Book"))[-1]["text"] == SORRY
    assert clinic.bookings() == []


def test_endless_tool_calls_stop(clinic):
    agent, client = make(clinic, *[tool("check_slots", doctor="Dr. Priya Raman", date="2027-01-05")] * 9)
    assert list(agent.turn("Loop"))[-1]["text"] == SORRY
    assert len(client.sent) == 5


def test_prompt_contains_date_language_and_hours(clinic):
    prompt = system_prompt(clinic.now(), "Tamil")
    assert "Monday, 2027-01-04" in prompt and "Tamil" in prompt and "5 pm to 8 pm" in prompt


def test_missing_credentials_give_a_clear_message(clinic):
    agent, client = make(clinic)
    client.api_key = None
    events = list(agent.turn("Hi"))
    assert [e["type"] for e in events] == ["error"] and "Not signed in" in events[0]["text"]
    assert client.sent == []
