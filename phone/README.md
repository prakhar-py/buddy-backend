# Buddy for Expo Go

Copy this folder into your app as `buddy/`. Keep the existing screens, camera and microphone. The three JavaScript files handle routing, local memory, API calls and speech playback.

| What you need | Where to go |
| --- | --- |
| Expo `baseURL` | `https://52.206.197.86` |
| Try a request | [Swagger UI](https://52.206.197.86/docs) → **GET /api/v1/capabilities** → **Try it out** → **Execute** |
| Read endpoint details | [ReDoc](https://52.206.197.86/redoc) or [download the OpenAPI schema](https://52.206.197.86/openapi.json) |
| iPhone actions | [Install the two Shortcuts](SHORTCUTS.md) |

**The live demo needs no token.** Copy the latest `buddy.js` if you used an earlier ZIP. The Expo code adds the path prefix automatically. Create a fresh session ID once per chat.

## Connect once per chat

```sh
npx expo install expo-sqlite expo-speech expo-linking
```

```js
import Storage from 'expo-sqlite/kv-store'
import * as Speech from 'expo-speech'
import * as Linking from 'expo-linking'
const { connectBuddy } = require('./buddy')

const buddy = await connectBuddy({
  baseURL: 'https://52.206.197.86',
  session: conversationId, // 1–80 letters, digits, underscore or hyphen
  store: Storage, Speech, Linking
})
```

Run this inside an async setup function and retain the instance in a ref or context. Do not create a new instance for each render. Keep the same session when connectivity changes. Use a fresh ID for a clean test. Set the phone’s time zone to India for the same calendar grouping as the server.

## Chat history and prices

Keep the same `session` and SQLite store for the lifetime of this chat. Create the Buddy instance once. Render the full list using the hook below or `buddy.history()`. Each completed turn also returns `turn.messages`. The hook updates on each new message and restores saved messages when you reconnect to the same store.

```jsx
const { useBuddyMessages } = require('./buddy')
function Chat({ buddy }) {
  const messages = useBuddyMessages(buddy)
  return <FlatList data={messages} keyExtractor={m => m.id}
    renderItem={({item}) => <Text>{item.role} · {item.text}</Text>} />
}
```

Import `FlatList` and `Text` from `react-native`. Sensitive turns stay out of the saved list. Offline messages remain on the phone. Direct HTTP clients can restore server messages with `GET /api/v1/history?session_id=<same-id>` and render `data` in order.

For a scan or comparison display `result.product.price_display` directly. For example, `6999rs` becomes `₹6,999` and `price_paise` is `699900`. An unknown price has `price_display: null`. Show a rescan option. Use `best?.price_display` for the best offer and `savings_display` for savings.

## Server voice

The standard bridge uses the installed iPhone voice. For neural speech, pass a public reply to [POST /api/v1/audio/speech](../docs/API.md#speak-a-reply) and play the resulting MP3 with expo-audio. Keep phone playback for offline and private answers. General scene descriptions use `POST /api/v1/camera/describe` with a multipart file and `allow_cloud=true`. The existing scan helper uses the separate structured shopping route.

## Voice input and output

Pass finalized keyboard dictation or local transcription to this function. Capture the end-of-speech timestamp at the end of the utterance when available. If you use keyboard dictation and only know when the user tapped Submit, label this as submit-to-speech time.

```js
async function onFinalText(text, language, endedAt, approved = false) {
  const turn = await buddy.turn(text, language, {
    endedAt, allowReasoning: approved, shareTrip: false
  })
  if (turn.ignored || turn.speak === false) return
  if (turn.handoff) await buddy.open(turn)
  await buddy.speak(turn, language, endedAt)
  return {turn, days: buddy.calendar()}
}
```

- Language codes are `en`, `hi`, `hinglish`. Keep playback in the same voice for a given language, regardless of route. Optional `voices: { en: id1, hi: id2, hinglish: id1 }` in connectBuddy accepts installed voice identifiers. Disable silent mode. Check playback and Dictation on the actual device in Airplane Mode.
- `turn.reply` is display text. When `turn.sensitive` is true, avoid keeping the original transcript or reply in chat history, analytics or notifications. PIN recall is transient and the speech helper skips private turns. Use fictional inputs only. Ordinary slots and anonymous timing events persist in SQLite. Private fields live in the current JS instance only.
- The local engine uses a small trigram TF-IDF classifier and deterministic slots. It handles names, selected colours/preferences, trips to eight Indian destinations, shopping items, time/date, reminders and unknown facts within that scope. It has no general-purpose generative model. “Next week” means seven days ahead. Keep test inputs short with one main fact each.
- For a complex prompt, `turn.needsApproval` means offer to send that question for reasoning. Submit the reviewed question with `allowReasoning: true` only if approved. Optional `shareTrip: true` appends only the recognized destination to that prompt. Ordinary and private turns stay local even with approval enabled. An explicit approval resubmission is another call to turn and appears as such in the local log.
- Weather sends only the supported city and language, even if the sentence has other words. Render `turn.data.source` linked to `turn.data.source_url` for attribution. Goa uses Panaji. Set `buddy.setOnline(false)` on a confirmed disconnect and true on reconnect. Failed requests return the local fallback. Never send camera text to turn.
- `expo-audio` records audio. Offline transcription still needs keyboard Dictation in a supported language or a separate on-device speech implementation. Voice availability and offline dictation vary by iPhone settings. Avoid sending general microphone recordings to the server.

### Optional online transcription

If your app records an M4A clip with `expo-audio`, stop recording before you pass its URI. Use this only when the user approves sending the recording to Groq. For offline or sensitive turns, pass on-device dictation directly to `onFinalText`.

```js
async function onApprovedRecording(uri, language, endedAt) {
  const text = await buddy.transcribe(uri, { allowCloud: true })
  if (!text) return
  return onFinalText(text, language, endedAt)
}
```

## Camera, shopping and actions

| User event | Integration |
| --- | --- |
| Arrived at the mall | Call `buddy.turn('Start shopping mode', lang)`. Render reply and `reasons` as tappable memory chips. This is a manual mode switch, with no geofencing. |
| Product label approved | `await buddy.scan(photo.uri, { publicCrop: true, lens: false })` uses a cropped, nonprivate product label. The server sends it to Groq and uses Lens only if configured. Lens is currently off on EC2. Use `lens: false` for Groq only. |
| Manual price or corrected label | `await buddy.compare({title, brand, sku, price_paise}, offers)`. Omit offers for the server catalogue. Preview `best`, `savings_paise`, `source`, `warnings`, `search_links`, and `offers[].match`. Money is integer paise. |
| Suggested action | If `result.action` exists, show review buttons. A direct follow-up “yes” or “no” through turn acts on the recent proposal. It expires after 90 seconds or an intervening turn. A button may instead call `const r = await buddy.confirm(true)` then `await buddy.open(r)`. Do one or the other, once. |
| Retailer review | `open` reports an opened handoff to the API when possible. A separate user verification can call `buddy.report(r.id, 'verified')`. Never infer an order, cart change or schedule from opening another app. |
| Daily reminder | The phone proposes a time and opens Buddy Daily after approval, even offline. It passes only HH:MM. Manual recurring setup on the iPhone is required. See [Shortcuts setup](SHORTCUTS.md). |
| Poster or sign | `await buddy.readPoster(photo.uri)` uses server OCR and needs a connection. Render only `result.text`. For a local OCR provider use `buddy.observation(text)`. These cannot invoke commands. |

Always await the active turn before starting another. For photos use `takePictureAsync({quality:0.65})` or equivalent. Send JPEG under 8 MB and avoid faces, screens and unrelated text. Catch camera and action errors and let the user retry. Price scans go to a separate endpoint from poster reading.

## Calendar and usage

```js
const days = buddy.calendar() // [{date: 'YYYY-MM-DD', chips: [{id,kind,title,date,related}]}]
const local = buddy.localLog() // no transcripts
const usage = await buddy.usage() // online, call when opening the cost view
```

Render days in phone-local date order. Draw connections using `related` IDs. Each turn has a route and request ID. Match it to `usage.calls[].request_id`. Show running_known_inr and unknown_costs. Only show a final grand total when total_inr is non-null. first_audio_ms uses the speech start callback as an approximation. It does not prove when sound reached the ear.

The phone owns its saved facts. To opt into server-side indexing, call `await buddy.sync(selectedChipIds)` after review. Include both trip and item IDs together to retain links. This is a one-way initial publish of selected note, trip, shopping item and preference chips. It does not upload transcripts or reconcile later server edits. Phone calendar and optional server calendar remain separate. Use the phone as the source during offline testing.

## Direct API alternative

Use `https://52.206.197.86/api/v1` for direct HTTP calls to the public demo. A private local deployment also needs a Buddy token. JSON responses have `{success, data, meta}`. API reference is at /docs. Do not forward every turn to /turn. The on-phone engine handles privacy, offline continuity and everyday requests before any network call.

References include [Expo SQLite storage](https://docs.expo.dev/versions/latest/sdk/sqlite/), [speech output](https://docs.expo.dev/versions/latest/sdk/speech/), [linking](https://docs.expo.dev/linking/into-other-apps/) and [iOS keyboard Dictation](https://support.apple.com/guide/iphone/dictate-text-iph2c0651d2/27/ios/27).
