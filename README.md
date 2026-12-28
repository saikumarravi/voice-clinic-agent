# Clinic Voice Receptionist

A voice agent that answers questions and books clinic appointments. You talk to it in the browser, it replies aloud, and you can interrupt it.

> Personal demo, built with AI assistance. The clinic, doctors and bookings are invented.

## Status

- Practice mode works by voice in Chrome. It uses scripted replies, not AI.
- 45 automated tests pass. They use a fake Claude client, so they make no API calls.
- The Claude mode and the 10 evaluation calls are written but **have not been run against the live API yet**.

## How it works

```
Microphone -> Chrome speech-to-text -> Python server -> Claude + booking tools
Speaker    <- browser text-to-speech <- one sentence at a time, as it is written
```

| Voice agent problem | What this demo does |
|---|---|
| Slow replies | Speaks each sentence as soon as it is complete, and shows where the time went |
| Caller interrupts | Stops the voice and the model at once, then tells the model what was heard |
| Agent hears itself | Ignores text that mostly matches its own recent words |
| Invented times or prices | Free times come only from a tool, and the database refuses invalid or double bookings |
| Medical questions and emergencies | Gives no advice, tells the caller to ring 108, and passes the call to staff |
| Indian languages | English, Tamil, Telugu and Hindi, including switching mid-call |

## Run it

Needs Python 3.9 or later and Chrome.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python server.py --practice   # scripted replies, no AI, no key, English only
python server.py              # Claude; needs credentials, uses paid credits
```

For Claude, first run `ant auth login`   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart

Then open http://localhost:8765. The default model is `claude-opus-5-6`; set `VOICE_MODEL` to compare another.

## Tests

```bash
pytest -q                     # free, no API calls
python evals/run_evals.py     # 10 scripted calls to Claude, uses paid credits
```

The evaluations check the booking in the database, tool use, unsafe or invented answers, reply length and language. They also report the time to first words. They test text conversations, not speech recognition accuracy.

## Limits

- Chrome's speech recognition may send audio to Google, so use invented details.
- The interruption delay depends on Chrome, and the echo filter can miss short answers. Use headphones.
- It runs in a browser, not on a phone line. A production version would need telephony audio, a streaming speech provider, its own voice activity detection, sign-in and call records.
