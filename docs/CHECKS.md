# Test results

## Ubuntu EC2 over HTTPS

On 19 December 2026 the Expo library ran in Node against the live EC2 demo without a token. Of 15 text turns, 13 ran locally, weather took 99 ms and Groq GPT-OSS 120B took 419 ms on the server. The two provider calls cost an estimated ₹0.0097254 at the configured exchange rate.

The Expo client now uses `intent: "answer"` for spoken cloud replies. This avoids the action planner, which sometimes returned a label outside the requested schema. The planner remains available through `intent: "ask"`.

| Live check | Result |
| --- | --- |
| Spoken replies over HTTP | All eight text requests succeeded. Median 362 ms between EC2 and Groq, 797 ms for the full HTTP call from the Mac. |
| English / Hinglish / Hindi | 274 / 349 / 438 ms in the EC2 ledger. All three matched the requested language. |
| Separate Bedrock Nova 2 Lite trial | 753 / 753 / 679 ms in the AWS playground with explicit language and reasoning off. No Bedrock code in the app. |

The Bedrock console and the EC2 ledger use different timing boundaries. These are small samples of complete text replies. They exclude the phone microphone, audio playback and speech synthesis.

Separate checks over HTTPS used a synthetic M4A clip and retail label. Whisper returned “Please turn on shopping mode.” Tesseract returned text with zero actions. Groq read ₹1,499. A linked trip and shopping item appeared together. Cloud review found a duplicate, and the API produced an approved Buddy Daily link. No shortcut ran on an iPhone.

## Development Mac

Run on 19 December 2026. Cloud calls used synthetic test inputs. The prices below use the model rates linked in [the API guide](API.md) and the configured example rate of ₹90 per US dollar. They are estimates, not an invoice or a benchmark of device speed.

## 15-turn client test

The same JavaScript used by the Expo adapter ran under Node, connected to the local HTTP server. This exercised 15 text turns in English, Hindi and Hinglish. Thirteen were handled in the JS process with no API request. Two required the network. The test disabled the network route in the client mid-session, exercised retrieval including a fictional private code and a never-supplied fact, restored the route and verified that the two outbound requests contained no code or private transcript. A simulated transport failure and a state reload were checked separately.

| Operation | Input / output tokens | Backend time | Estimated running INR |
| --- | --- | --- | --- |
| Current weather, Open-Meteo | 0 / 0 | 999 ms | 0 |
| Planning, GPT-OSS 20B | 500 / 191 | 832 ms | 0.0138384 |

The cost for that test was **₹0.0138384**. Inspect the measured HTTP ledger on the prepared Mac via GET /api/v1/usage?session_id=qa-1797671900160 with the client bearer token. The session contains no demo content and no credentials in the ledger. It is not bundled in the portable ZIP.

## Separate live integration checks

| Check | Result | Backend time | Estimated INR |
| --- | --- | --- | --- |
| Mac Vision OCR | Read 236 characters, no actions | Not measured in this HTTP check | 0 |
| Qwen product OCR | Read ₹1,499 from a synthetic retail tag. 1,932 input and 43 output tokens | 1,850 ms | 0.154584 |
| GPT-OSS 120B review | Proposed one duplicate memory for review. 393 input and 107 output tokens | 683 ms | 0.0185094 |

The two additional provider calls were outside the 15-turn run. Price matching, potential savings and Shortcuts transitions were checked against fixtures. A live Lens query requires separate credentials. No real order, message or calendar change was made.

## Limits

This is a text-based laptop integration result. It does not measure speech recognition accuracy, device model speed, first audible word or background operation on iOS. The local model is a compact intent classifier with slot extraction. It cannot sustain unrestricted multilingual conversation. The cloud route uses text generation and common phone-side playback. It is not a live speech-to-speech model. Test actual Expo Go playback, keyboard Dictation, Bluetooth routing if used and user-installed Shortcuts on the phone. The iPhone needs a connection to the Mac for Mac OCR.
