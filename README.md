# Buddy

[Expo setup](phone/README.md) · [Try the live API](https://52.206.197.86/docs) · [Read the API guide](docs/API.md) · [Run on EC2](deploy/README.md)

The Expo client handles common questions and saved facts on the phone. The FastAPI service handles Groq reasoning, transcription, speech playback, camera descriptions, product scans, weather and optional memory sync. The offline client uses an intent classifier and slots. It has no embedded generative model.

## Connect the app

Copy [`phone/`](phone/) into your Expo project as `buddy/`. Pass `https://52.206.197.86` as `baseURL`. The live demo needs no token. [The Expo guide](phone/README.md) covers speech, camera input, shopping, calendar chips and iOS Shortcuts. There is no frontend to build here.

## Run locally

Use Python 3.10 or later. A fresh checkout has no provider credentials.

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
cp .env.example .env
# Add provider keys to .env on this computer.
./run.sh
```

Open [local Swagger](http://127.0.0.1:8000/docs) and use **Authorize**. In a second terminal, `./run.sh --token | pbcopy` copies the generated local token on macOS. If you set `BUDDY_TOKEN`, use that value instead. The EC2 demo uses `BUDDY_PUBLIC_DEMO=1` and a separate database.

- `./run.sh --port 8001` selects another local port. The app binds to loopback.
- `./run.sh --prepare-ocr` prepares Apple Vision on macOS with Swift command-line tools. On Ubuntu install `tesseract-ocr` and `tesseract-ocr-hin` first.
- `BUDDY_DATA_DIR` holds the database, generated token and optional `offers.json`. The launcher keeps the prepared Mac's existing private folder and defaults to `.runtime/` in a fresh checkout.
- Use a new `session_id` for each chat. The phone retains its own offline facts.

## Find the code

| Folder | Responsibility |
| --- | --- |
| [phone](phone/) | Copyable Expo library and [Shortcut instructions](phone/SHORTCUTS.md) |
| [backend/api](backend/api/) | Assistant, memory, shopping, media and audit endpoints |
| [backend/storage](backend/storage/) | SQLite schema, calendar memory, actions, activity and usage ledger |
| [backend/integrations](backend/integrations/) | Groq, weather, price matching, Lens, OCR and Shortcut URLs |
| [deploy](deploy/) | Nginx, systemd and HTTPS renewal |
| [docs](docs/) | [HTTP examples](docs/API.md), [live schema snapshot](docs/openapi.json) and [test results](docs/CHECKS.md) |
| [tests](tests/) | Python tests and Node tests for the phone library |

## Optional server speech

The live endpoint is [documented here](docs/API.md#speak-a-reply). To run it on another machine, activate the API virtual environment and install the [Supertonic 3 model](https://huggingface.co/Supertone/supertonic-3) outside the checkout. Review the model's [OpenRAIL license](https://huggingface.co/Supertone/supertonic-3/blob/main/LICENSE). The setup downloads about 383 MiB of assets.

```sh
export BUDDY_TTS_DIR="$HOME/.local/share/buddy/supertonic-3"
./scripts/setup-voice.sh
./run.sh
```

Keep the same variable set at startup. Check `GET /api/v1/capabilities` for `tts` and `voices`. The rest of the service works without the optional speech pack.

## Verify

Run `./scripts/check.sh` with Python dependencies installed and Node 18+. It uses test doubles for online services and checks the public OpenAPI snapshot. After an API change, run `./scripts/openapi.sh` and review the diff in `docs/openapi.json`. To run the 15-turn client test against a live server, run the following command. Private servers also need `BUDDY_TOKEN` in the environment. This sends one weather request and one billable Groq prompt.

```sh
BUDDY_URL=https://52.206.197.86 node tests/phone/test_buddy.js --live
```
