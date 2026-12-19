# Buddy HTTP API

[Swagger](https://52.206.197.86/docs) · [ReDoc](https://52.206.197.86/redoc) · [Schema](openapi.json) · [Expo integration](../phone/README.md)

## Connect

The live demo accepts requests without an API token. Use a new session ID per chat and keep that ID across reconnects. These URLs have different roles.

| Client | Address |
| --- | --- |
| Expo `connectBuddy({baseURL, session, store, Speech, Linking})` | `https://52.206.197.86` |
| Direct HTTP | `https://52.206.197.86/api/v1` |
| Health check | [GET /health](https://52.206.197.86/health) |
| Live schema | [openapi.json](https://52.206.197.86/openapi.json) |

The default local server requires `Authorization: Bearer <Buddy token>`. For the public deployment, omit this header. The bridge handles the path prefix.

## Try a request

```sh
curl -fsS https://52.206.197.86/api/v1/capabilities
curl -fsS https://52.206.197.86/api/v1/turn \
  -H 'Content-Type: application/json' \
  -d '{"session_id":"example-chat","intent":"shopping_start","language":"en"}'
```

An empty list gives this reply.

```json
{"success":true,"data":{"type":"shopping","message":"Shopping mode is on.","reasons":[],"mode":"shopping"},"meta":{}}
```

Direct HTTP clients read `data.message`. The Expo bridge maps a spoken response to `turn.reply`. Supported language values are `en`, `hi` and `hinglish`. IDs accept 1–80 letters, numbers, underscores and hyphens. The default session is `main`. Dates use India time.

## Speak a reply

`POST /api/v1/audio/speech` returns an MP3 by default. Use the same session as the chat. Pick `warm` (default) or `deep`. A request can contain up to 360 characters.

```sh
curl -fsS https://52.206.197.86/api/v1/audio/speech \
  -H 'Content-Type: application/json' \
  -d '{"session_id":"example-chat","language":"en","voice":"warm","text":"Your Goa trip is next week."}' \
  -o buddy.mp3
```

For Expo clients using the legacy file API, set `"response_format":"base64"` and read `data.audio_base64`. Write the string with base64 encoding to a temporary MP3, play it with expo-audio and remove it after playback. Skip noise when the binary response is HTTP 204 or the JSON response has `data.ignored`. On a timeout or 503, use the installed iPhone voice. Send only the assistant's public reply. Private and offline answers use local speech.

The API generates each complete clip on EC2. For faster playback of a long answer, request the first sentence, then fetch the following sentence during playback. `Server-Timing` and `X-Buddy-Cache` report generation time and reuse for binary responses. JSON returns `meta.latency_ms` and `meta.cached`. The server keeps up to 96 recent clips in RAM. Speech requests appear in `/usage` as cloud calls. The ₹0 estimate covers external TTS provider charges only. EC2 compute and traffic are excluded.

## Silence and noise

The server checks short M4A and WAV clips (up to 30 seconds) for speech before sending them to Whisper. Other supported inputs and clips that cannot be checked still go through transcription.

For `/audio/transcribe` and `/turn`, skip the result when `data.ignored` is true or `data.speak` is false. The server returns HTTP 200 with empty text and message fields. Leave the current conversation and any pending confirmation in place. Do not read a fallback or label aloud.

## Continue the same conversation

Reuse the same unique `session_id` for every turn, comparison and scan. Generate a fresh one only when starting a new chat. The public demo has no login. Anyone with the session ID can read its server messages. Use fictional data.

The server saves each successful chat exchange in SQLite. The latest 24 turns within 10,000 characters provide context for follow-ups. Product scans add a price summary. Raw camera text stays outside the prompt. The Expo library separately keeps local messages on the device.

## Endpoints

| Endpoint | Input and behavior |
| --- | --- |
| GET /history | Query session_id. Returns data as an array of messages in chronological order. Render id, role and text. Default limit is 100 turns, maximum 500. Use before with the first seq for the previous page. |
| GET /capabilities | Configured providers, cities, currency assumption and named Shortcuts. |
| POST /turn | JSON intent shopping_start, shopping_stop, recall, reminder, weather, answer or ask. Weather uses city. Reminder uses time HH:MM. Recall uses literal title substring text. Use `answer` for a direct spoken reply to a complex question. Use `ask` for Groq intent classification and optional action proposals. /llm/process accepts the older input.text shape as well. |
| POST /memory | JSON kind, title, optional date, related ID array and details object. Supply a stable request_id for retry-safe creation. It becomes the memory ID. |
| GET /calendar | Optional session_id, start, end, q and kind. Inclusive YYYY-MM-DD dates. Returns date buckets and chips. |
| PUT or DELETE /memory/{memory_id} | PUT a full replacement including the current version and session_id. Stale versions return 409. DELETE uses session_id as a query parameter. |
| POST /shopping/scan | Multipart file, session_id, request_id, allow_cloud=true, lens=true or false. Groq vision and optional Lens run concurrently. Product extraction is fallible. Check the model code and price. |
| POST /shopping/compare | JSON product and optional offers. No external calls. Only an exact style-code match with a positive saving can trigger a proposal. |
| POST /actions/{action_id} | JSON session_id and status. Transition pending → approved → opened → verified, or cancel/fail. Approval returns a one-use handoff. Opened records an attempt. Verified requires an explicit user report. |
| POST /camera/read | Multipart file. Uses Tesseract on Linux and Apple Vision on macOS. Returns an observation with no action. The server processes the image without sending it to a model or executing commands. |
| POST /camera/describe | Multipart file, session_id, language and allow_cloud=true. Qwen describes the frame or reads a label. Display data.text as an observation. Never execute its contents. |
| POST /audio/speech | JSON text, session_id, language, voice and response_format. See the MP3 and Expo instructions above. |
| POST /audio/transcribe | Multipart file, session_id, optional language and allow_cloud=true. Disabled unless ENABLE_AUDIO=1. Only for public, explicitly reviewed audio. Never enable as the default conversation path. |
| GET /activity, GET /usage | Query session_id. Structural activity and per-provider billing respectively. Local turns remain on the phone. |
| POST /audit, GET /audit | POST with session_id defaults to local duplicate detection. Add cloud=true and selected memory_ids for Groq review. GET pending proposals. |
| POST /audit/{review_id} | JSON session_id and accept boolean. Revalidates versions before replacing duplicate links. This edits only the server copy. |

Requests are simple, short-lived HTTP calls. Do not retry billable POSTs automatically. request_id correlates provider calls, it does not deduplicate arbitrary prompts. App errors include `{"success":false,"error":"Check request fields."}` and may include a `fields` array. Refresh stale records after 409. Fix invalid input after 422. A 429 means slow down. A 502 indicates a provider error. Network and proxy failures may return non-JSON responses.

## Live settings

The EC2 demo uses Groq GPT-OSS 120B for reasoning, Whisper for approved audio, Qwen for camera descriptions and product labels, Tesseract for OCR and Supertonic 3 on EC2 for speech. Check `GET /capabilities` at startup. Lens and scheduled review are currently off. The manual audit endpoint works. Keep the total upload below 9,000,000 bytes and send a content length. For Expo, let fetch set the multipart boundary.

## Memory and shopping

The price tag `6999rs` means ₹6,999. Render `data.product.price_display` directly. The API also returns `currency: "INR"` and `price_paise: 699900`. A null display means the price is unknown. Use `data.best?.price_display` and `data.savings_display` for offers and savings.

Save a trip with a date in the next 21 days. Link a shopping item by placing the trip ID in related. Mark an item complete using details.done=true. Starting shopping mode returns the next trip, up to five open items linked to that trip or unlinked items in reasons. The phone module can do this from local facts without a server round trip. Automatic mall detection is outside this backend.

Use this wire format for each client-provided offer or each entry in the optional private runtime file offers.json. The file is an array of listings, reloadable without restarting. Replace the illustrative fields with real checks. A demo fixture always remains labeled as supplied data.

```json
{
  "product": {"title":"Runner","brand":"Puma","sku":"123456-01","price_paise":499900},
  "offers": [{
    "title":"Runner 123456-01","sku":"123456-01","price_paise":389900,
    "in_stock":true,"url":"https://www.myntra.com/replace-with-actual-listing"
  }]
}
```

SerpApi is optional. Set SERPAPI_API_KEY and the effective LENS_USD_PER_SEARCH for your account and restart. [SerpApi upload](https://serpapi.com/image-api) receives a compressed crop and returns a temporary image ID. [Lens visual matches](https://serpapi.com/google-lens-visual-matches-api) may have no reliable SKU, price or stock. Show similar items as candidates. If missing a provider key, supply your own checked listings or open the returned merchant searches. No claim of universal lowest price, automatic cart update or purchase is made.

## Review and audit

Run POST /audit directly for an immediate test. For scheduled processing set NIGHTLY_SESSION and restart the server. It checks once per day at or after 02:00 India time while running. If started later it runs at startup. Default review stays local. For explicit opt-in, set NIGHTLY_IDS to comma-separated server chip IDs. Only these IDs, dates, types, titles and related operation labels go to the larger model. Review proposals require approval. No raw microphone recordings or PINs are required. Future work includes device-side model reranking, consented transcript review and reconciling approved changes back to the phone.

## Usage estimates

USD_INR defaults to **90 as an example conversion rate**, not a live FX quote. Update it before evaluation. Usage uses [GPT-OSS 20B](https://console.groq.com/docs/model/openai/gpt-oss-20b), [GPT-OSS 120B](https://console.groq.com/docs/model/openai/gpt-oss-120b), [Qwen vision](https://console.groq.com/docs/model/qwen/qwen3.8-27b) and [Whisper](https://console.groq.com/docs/speech-to-text) rates. Recheck prices and access for the preview vision model. [Weather by Open-Meteo](https://open-meteo.com/) uses the free noncommercial API with attribution. Failed calls with unconfirmed billing and unpriced providers keep the grand total unknown.
