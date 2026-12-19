# Buddy HTTP API

[Swagger](https://52.206.197.86/docs) · [ReDoc](https://52.206.197.86/redoc) · [Schema](openapi.json) · [Expo integration](../phone/README.md)

Direct HTTP clients use `https://52.206.197.86/api/v1`. Send `Authorization: Bearer <Buddy token>`. The Expo bridge takes just the origin.

## API contract

Use /api/v1 as the prefix. All business routes require a bearer token. For ngrok development add `ngrok-skip-browser-warning: 1`. GET /health is public and only reports process status. Sessions default to main. Use a unique session_id per chat. Identifiers accept letters, numbers, underscores and hyphens up to 80 characters. On success read data and meta. Errors use success false and an error string.

| Endpoint | Input and behavior |
| --- | --- |
| GET /capabilities | Configured providers, cities, currency assumption and named Shortcuts. |
| POST /turn | JSON intent shopping_start, shopping_stop, recall, reminder, weather or ask. Weather uses city. Reminder uses time HH:MM. Recall uses literal title substring text. Ask sends reviewed text to Groq. /llm/process accepts the older input.text shape as well. |
| POST /memory | JSON kind, title, optional date, related ID array and details object. Supply a stable request_id for retry-safe creation. It becomes the memory ID. |
| GET /calendar | Optional session_id, start, end, q and kind. Inclusive YYYY-MM-DD dates. Returns date buckets and chips. |
| PUT or DELETE /memory/{id} | PUT a full replacement including the current version and session_id. Stale versions return 409. DELETE uses session_id as a query parameter. |
| POST /shopping/scan | Multipart file, session_id, request_id, allow_cloud=true, lens=true or false. Groq vision and optional Lens run concurrently. Product extraction is fallible. Check the model code and price. |
| POST /shopping/compare | JSON product and optional offers. No external calls. Only an exact style-code match with a positive saving can trigger a proposal. |
| POST /actions/{id} | JSON session_id and status. Transition pending → approved → opened → verified, or cancel/fail. Approval returns a one-use handoff. Opened records an attempt. Verified requires an explicit user report. |
| POST /camera/read | Multipart file. Uses Tesseract on Linux and Apple Vision on macOS. Returns an observation with no action. The server processes the image without sending it to a model or executing commands. |
| POST /audio/transcribe | Multipart file, session_id and allow_cloud=true. Disabled unless ENABLE_AUDIO=1. Only for public, explicitly reviewed audio. Never enable as the default conversation path. |
| GET /activity, GET /usage | Query session_id. Structural activity and per-provider billing respectively. Local turns remain on the phone. |
| POST /audit, GET /audit | POST with session_id defaults to local duplicate detection. Add cloud=true and selected memory_ids for Groq review. GET pending proposals. |
| POST /audit/{id} | JSON session_id and accept boolean. Revalidates versions before replacing duplicate links. This edits only the server copy. |

Requests are simple, short-lived HTTP calls. Do not retry billable POSTs automatically. request_id correlates provider calls, it does not deduplicate arbitrary prompts. One shared test token, one process and a single laptop are intentional POC limits. No multi-user security or always-on scheduler guarantees are implied.

## Memory and shopping

Save a trip with a date in the next 21 days. Link a shopping item by placing the trip ID in related. Mark an item complete using details.done=true. Starting shopping mode returns the next trip, its open shopping items and unlinked items in reasons. The phone module can do this from local facts without a server round trip. Automatic mall detection is outside this backend.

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
