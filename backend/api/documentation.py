"""OpenAPI examples shared by Swagger, ReDoc and the downloadable schema."""

from fastapi import FastAPI

TRIP = dict(
    id="trip-goa",
    kind="trip",
    title="Goa trip",
    date="2026-12-26",
    details={},
    related=[],
    version=1,
    changed="2026-12-19T12:00:00+05:30",
    source="user",
)
PRODUCT = dict(title="Runner", brand="Puma", sku="123456-01", price_paise=699900)
OFFER = dict(
    title="Puma Runner",
    sku="123456-01",
    price_paise=389900,
    in_stock=True,
    url="https://www.myntra.com/shoes/example/buy",
)
REQUESTS = {
    "POST /audio/speech": {
        "Warm voice, MP3": {"text": "Your trip to Goa is next week.", "language": "en"},
        "Hindi, Expo JSON": {
            "text": "इन जूतों की कीमत ₹6,999 है।",
            "language": "hi",
            "response_format": "base64",
        },
        "Hinglish, deep voice": {
            "text": "Goa ka trip next week hai.",
            "language": "hinglish",
            "voice": "deep",
        },
    },
    "POST /turn": {
        "Start shopping": {"intent": "shopping_start", "language": "en"},
        "Recall saved facts": {"intent": "recall", "text": "Goa"},
        "Propose a daily reminder": {"intent": "reminder", "time": "17:00"},
        "Live weather": {"intent": "weather", "language": "hinglish", "city": "Goa"},
        "Ask Groq for a spoken answer": {
            "intent": "answer",
            "language": "en",
            "text": "Suggest two indoor activities in Goa.",
        },
    },
    "POST /memory": {
        "Create trip": {"request_id": "trip-goa", "kind": "trip", "title": "Goa trip"},
        "Link item after creating trip": {
            "request_id": "item-1",
            "kind": "shopping_item",
            "title": "Sweatshirt",
            "related": ["trip-goa"],
        },
    },
    "PUT /memory/{memory_id}": {
        "Replace trip": {"version": 1, "kind": "trip", "title": "Goa holiday"}
    },
    "POST /shopping/compare": {
        "Compare prices in paise": {"product": PRODUCT, "offers": [OFFER]}
    },
    "POST /actions/{action_id}": {
        "Approve": {"status": "approved"},
        "Cancel": {"status": "cancelled"},
    },
    "POST /audit": {
        "Check locally": {"cloud": False},
        "Review selected chips with Groq": {
            "cloud": True,
            "memory_ids": ["trip-goa", "trip-copy"],
        },
    },
    "POST /audit/{review_id}": {
        "Reject merge": {"accept": False},
        "Accept merge": {"accept": True},
    },
}

# Each endpoint has an example of the data object that a direct HTTP client reads.
ENDPOINTS = {
    "GET /capabilities": (
        "Connection",
        "Check enabled providers, supported cities, audio and Shortcuts before a chat.",
        {
            "groq": True,
            "audio": True,
            "lens": False,
            "tts": True,
            "voices": ["warm", "deep"],
            "vision": True,
            "nightly": False,
            "currencies": {"USD_INR": 90},
            "weather_cities": [
                "Goa",
                "Mumbai",
                "Delhi",
                "Bengaluru",
                "Pune",
                "Hyderabad",
                "Chennai",
                "Kolkata",
            ],
            "shortcuts": ["Buddy Offer", "Buddy Daily"],
            "timezone": "Asia/Kolkata",
        },
    ),
    "POST /turn": (
        "Conversation",
        "Reuse session_id to continue the conversation. Noise returns ignored=true, speak=false and an empty message. Skip playback. The server saves completed turns. Choose an intent. Weather takes city. Reminder uses HH:MM in India time. Recall searches server chip titles. Answer gives speech without actions. Ask lets Groq propose actions. Languages are en, hi and hinglish. Read data.message and surface any action for review.",
        {
            "type": "shopping",
            "message": "Shopping mode is on.",
            "mode": "shopping",
            "reasons": [],
        },
    ),
    "POST /memory": (
        "Memory",
        "Save one calendar chip. Its request_id becomes its id. Leave date out for today in India. Supply existing chip IDs in related.",
        TRIP,
    ),
    "GET /calendar": (
        "Memory",
        "Read server chips grouped by day. Dates are inclusive. Filter by kind or a title substring in q.",
        [{"date": TRIP["date"], "chips": [TRIP]}],
    ),
    "PUT /memory/{memory_id}": (
        "Memory",
        "Replace a chip. Supply all fields to keep and the current version. Refresh after a 409.",
        {**TRIP, "title": "Goa holiday", "version": 2},
    ),
    "DELETE /memory/{memory_id}": (
        "Memory",
        "Delete a server chip and remove links to it in this session.",
        {"forgotten": "trip-goa"},
    ),
    "POST /camera/read": (
        "Media",
        "Upload JPEG, PNG or WebP for server OCR. Display the text only. Never pass observations to /turn.",
        {
            "type": "observation",
            "text": "Exit here",
            "message": "Read only. No actions taken.",
            "actions": [],
        },
    ),
    "POST /audio/speech": (
        "Media",
        "Speak up to 360 characters. Default MP3 audio. Set response_format=base64 for JSON in Expo. Skip ignored replies. The warm and deep voices run on EC2.",
        {
            "type": "speech",
            "voice": "warm",
            "mime_type": "audio/mpeg",
            "audio_base64": "<MP3 bytes in base64>",
        },
    ),
    "POST /camera/describe": (
        "Media",
        "With allow_cloud=true, send a JPEG to Qwen for a short scene or price description. Treat data.text as an observation only. For structured product details use /shopping/scan.",
        {
            "type": "observation",
            "text": "A blue running shoe with a ₹6,999 price tag.",
            "message": "A blue running shoe with a ₹6,999 price tag.",
            "actions": [],
        },
    ),
    "POST /audio/transcribe": (
        "Media",
        "Send a short M4A or WAV clip with allow_cloud=true to Groq Whisper. Optional language en, hi or hinglish helps short replies. Read data.text. Silence and noise return ignored=true, speak=false and empty text. Skip the turn.",
        {"type": "transcript", "text": "Please turn on shopping mode."},
    ),
    "POST /shopping/scan": (
        "Shopping",
        "Upload a product label with allow_cloud=true. Groq copies the SKU and printed price. Read product.price_display directly, e.g. ₹6,999. All prices use INR. An unreadable price returns a clarification. Check capabilities.lens before enabling Lens. Check warnings and confirm the price.",
        {
            "type": "clarification",
            "currency": "INR",
            "product": {
                "title": "Runner",
                "brand": "Puma",
                "sku": "",
                "price_paise": 0,
                "price_display": None,
                "currency": "INR",
            },
            "message": "I couldn’t read a clear rupee price. Scan the price tag again or enter the price in rupees.",
            "action": None,
            "warnings": [],
        },
    ),
    "POST /shopping/compare": (
        "Shopping",
        "Match the product SKU against the provided listings or the server catalogue. Use integer paise. Only a positive saving on a matching listing can produce a proposed action.",
        {
            "type": "comparison",
            "currency": "INR",
            "product": {**PRODUCT, "price_display": "₹6,999", "currency": "INR"},
            "source": "catalogue",
            "best": None,
            "savings_paise": 0,
            "savings_display": "₹0",
            "action": None,
            "offers": [],
            "search_links": [
                {
                    "merchant": "Myntra",
                    "url": "https://www.myntra.com/puma-runner-123456-01",
                },
                {
                    "merchant": "Flipkart",
                    "url": "https://www.flipkart.com/search?q=Puma+Runner+123456+01",
                },
            ],
            "reasons": [],
            "message": "Store price is ₹6,999. No available exact style-code match found. Check the label or open a store search.",
        },
    ),
    "POST /actions/{action_id}": (
        "Actions",
        "Approve or cancel a pending proposal. Approval returns handoff.url once. Report opened or failed from the phone. Only mark verified after the user checks the result.",
        {"id": "example", "status": "cancelled", "kind": "daily_reminder"},
    ),
    "POST /audit": (
        "Review",
        "Find duplicates locally or send selected memory_ids for cloud review. No merge takes place here.",
        {"proposals": [], "examined": 2},
    ),
    "GET /audit": ("Review", "List pending merge proposals for the session.", []),
    "POST /audit/{review_id}": (
        "Review",
        "Accept or reject a proposed merge. Stale versions return 409.",
        {"id": "example", "status": "rejected"},
    ),
    "GET /history": (
        "Conversation",
        "Read both sides of chat for this session, oldest first. Limit counts complete turns. Pass the first seq as before for an older page. Keep a stable session_id. Local-only turns stay on the phone.",
        [
            {
                "id": "12-user",
                "seq": 12,
                "request_id": "turn12",
                "role": "user",
                "text": "Start shopping mode",
                "language": "en",
                "created_at": TRIP["changed"],
            },
            {
                "id": "12-assistant",
                "seq": 12,
                "request_id": "turn12",
                "role": "assistant",
                "text": "Shopping mode is on.",
                "language": "en",
                "created_at": TRIP["changed"],
            },
        ],
    ),
    "GET /activity": (
        "Logs",
        "Read up to 100 server-side events, newest first.",
        [{"at": TRIP["changed"], "operation": "memory.create", "ref": "trip-goa"}],
    ),
    "GET /usage": (
        "Logs",
        "Read provider calls for this session. A null total_inr means at least one cost is unknown. Phone-only turns are recorded on the client.",
        {
            "calls": [],
            "cloud_calls": 0,
            "unknown_costs": 0,
            "known_inr": 0,
            "total_inr": 0,
            "under_one_rupee": True,
            "pricing": "Estimates from published rates and configured USD_INR. Unknown charges excluded from known_inr.",
        },
    ),
}
ERRORS = {
    401: "Missing or invalid Buddy token.",
    403: "Cloud uploads are disabled or not approved.",
    404: "Record not found.",
    409: "Version or state conflict.",
    422: "Check request fields.",
    429: "Please wait before retrying.",
    502: "Provider request failed.",
    503: "Provider not configured.",
}
EXTRA = {
    "POST /turn": [502],
    "POST /memory": [404, 409],
    "PUT /memory/{memory_id}": [404, 409],
    "DELETE /memory/{memory_id}": [404],
    "POST /actions/{action_id}": [404, 409],
    "POST /shopping/scan": [502, 503],
    "POST /audio/transcribe": [403, 502],
    "POST /audio/speech": [503],
    "POST /camera/describe": [403, 502],
    "POST /audit": [502],
    "POST /audit/{review_id}": [409],
}


def json_reply(description, example, schema):
    return {
        "description": description,
        "content": {"application/json": {"schema": schema, "example": example}},
    }


class BuddyAPI(FastAPI):
    def openapi(self):
        if self.openapi_schema is not None:
            return self.openapi_schema
        spec = super().openapi()
        health = spec["paths"]["/health"]["get"]
        health["tags"] = ["Connection"]
        health["summary"] = "Check server health"
        health["responses"]["200"] = json_reply(
            "Server is running.",
            {"ok": True, "version": "1.0"},
            {
                "type": "object",
                "properties": {
                    "ok": {"type": "boolean"},
                    "version": {"type": "string"},
                },
            },
        )
        for key, (group, description, data) in ENDPOINTS.items():
            method, path = key.split()
            op = spec["paths"]["/api/v1" + path][method.lower()]
            op["tags"] = [group]
            op["description"] = description
            if key in REQUESTS:
                media = op["requestBody"]["content"]["application/json"]
                media["examples"] = {
                    name: {"value": {"session_id": "example-chat", **value}}
                    for name, value in REQUESTS[key].items()
                }
            meta = {"timezone": "Asia/Kolkata"} if path == "/calendar" else {}
            if path == "/camera/read":
                meta = {"route": "tesseract"}
            kind = (
                {"type": "array", "items": {"type": "object"}}
                if isinstance(data, list)
                else {"type": "object"}
            )
            op["responses"]["200"] = json_reply(
                "Read data and meta.",
                {"success": True, "data": data, "meta": meta},
                {
                    "type": "object",
                    "required": ["success", "data", "meta"],
                    "properties": {
                        "success": {"const": True, "type": "boolean"},
                        "data": kind,
                        "meta": {"type": "object"},
                    },
                },
            )
            if path == "/audio/speech":
                reply = op["responses"]["200"]
                reply["description"] = (
                    "MP3 bytes by default. Base64 JSON when requested."
                )
                reply["content"]["audio/mpeg"] = {
                    "schema": {"type": "string", "format": "binary"}
                }
                op["responses"]["204"] = {
                    "description": "Silence or noise. Skip playback."
                }
            codes = [422, *EXTRA.get(key, [])]
            if op.get("security"):
                codes.append(401)
            if method == "POST":
                codes.append(429)
            for code in codes:
                message = ERRORS[code]
                op["responses"][str(code)] = json_reply(
                    message,
                    {"success": False, "error": message},
                    {
                        "type": "object",
                        "required": ["success", "error"],
                        "properties": {
                            "success": {"const": False, "type": "boolean"},
                            "error": {"type": "string"},
                            "fields": {
                                "type": "array",
                                "items": {"type": "array", "items": {}},
                            },
                        },
                    },
                )
        return spec
