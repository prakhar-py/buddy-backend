# Test results

## Ubuntu EC2 over HTTPS

On 19 December 2026, 42 Python tests passed on both Ubuntu and macOS. The Expo library ran in Node against EC2. It handled 13 of 15 text turns locally. Live weather and Groq answered the other two. The session ledger estimated ₹0.0148689 at the configured exchange rate.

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
