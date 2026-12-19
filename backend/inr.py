"""Keep printed rupees, integer paise and display text separate."""

import re

INDIA = (
    "The user is in India. Use only Indian examples, locations, services and retailers "
    "that are relevant to the request. Use IST, kilometres, kilograms and Celsius. "
    "Quote money only in Indian rupees (INR), with ₹ and Indian grouping, e.g. ₹6,999 "
    "and ₹1,25,000. An unmarked local price is in rupees. Preserve the supplied amount. "
    "Never shift a decimal point, assume dollars, relabel foreign money or invent an exchange rate. "
    "If no reliable INR amount is available, ask for the rupee price. "
)
_UNIT = r"(?:₹|INR|Rs\.?|rupees?|रु\.?|रुपये|रुपए|रुपया)"
_NUMBER = (
    r"(?:\d{1,8}|\d{1,2}(?:,\d{2}){0,2},\d{3}|\d{1,3}(?:,\d{3}){1,2})(?:\.\d{1,2})?"
)
_TAG = re.compile(
    rf"(?:M\.?R\.?P\.?\s*:?\s*)?(?P<before>{_UNIT})?\s*(?P<amount>{_NUMBER})"
    rf"\s*(?P<after>{_UNIT})?\s*(?:/-)?\s*\*?",
    re.I,
)
_FOREIGN = re.compile(
    r"[$€£¥₽₩₱฿₫৳]|(?<![a-z])(?:dollars?|bucks|"
    r"usd|eur|gbp|aed|cad|aud|sgd|jpy|cny|pkr|bdt|npr|lkr|sar|chf|"
    r"euros?|pounds? sterling|dirhams?|yen|yuan)(?![a-z])|डॉलर|डालर|यूरो|दिरहम",
    re.I,
)


def foreign_money(text: str) -> bool:
    return bool(_FOREIGN.search(text))


def parse_price(text: str, *, assume_inr: bool = True) -> int:
    """Parse one printed price. Zero means unknown, never an inferred discount."""
    if not isinstance(text, str) or len(text) > 64:
        return 0
    match = _TAG.fullmatch(text.strip())
    if not match or not (assume_inr or match["before"] or match["after"]):
        return 0
    whole, _, fraction = match["amount"].replace(",", "").partition(".")
    paise = int(whole) * 100 + int(fraction.ljust(2, "0"))
    return paise if 0 < paise <= 1_000_000_000 else 0


def display(paise: int) -> str:
    """Format Indian lakhs and crores without rounding or float conversion."""
    whole, fraction = divmod(paise, 100)
    head, tail = str(whole)[:-3], str(whole)[-3:]
    while head:
        tail = head[-2:] + "," + tail
        head = head[:-2]
    return "₹" + tail + (f".{fraction:02}" if fraction else "")


def price_fields(paise: int) -> dict:
    return {
        "currency": "INR",
        "price_paise": paise,
        "price_display": display(paise) if paise else None,
    }


def clarification(lang: str) -> str:
    return {
        "en": "I couldn’t verify the price in rupees. What does the Indian price tag say?",
        "hi": "रुपये में कीमत साफ़ नहीं है। टैग पर कितने रुपये लिखे हैं?",
        "hinglish": "Rupees mein price clear nahi hai. Tag par kitne rupaye likhe hain?",
    }[lang]


# Keep rejecting bare numeric codes. Only clearly marked rupee amounts are prices.
_TAGGED = re.compile(
    rf"(?<!\w){_UNIT}\s*{_NUMBER}(?![\w,])|(?<![\w,]){_NUMBER}\s*{_UNIT}(?!\w)", re.I
)


def has_unmarked_code(text: str) -> bool:
    return bool(re.search(r"(?<!\d)\d{4,8}(?!\d)", _TAGGED.sub(" ", text)))
