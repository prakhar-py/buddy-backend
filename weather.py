"""One current-weather lookup, using fixed public locations and no user GPS data.

Free endpoint for non-commercial use. Display the attribution link from the response.
See https://open-meteo.com/en/terms and https://open-meteo.com/en/docs.
"""

import asyncio
import math
import time
from datetime import datetime, timedelta, timezone

import httpx

CITIES = {
    "Goa": (15.4909, 73.8278),  # Panaji, not an average over the entire state
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Bengaluru": (12.9716, 77.5946),
    "Pune": (18.5204, 73.8567),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Kolkata": (22.5726, 88.3639),
}
_HINDI = {
    "Goa": "पणजी, गोवा",
    "Mumbai": "मुंबई",
    "Delhi": "दिल्ली",
    "Bengaluru": "बेंगलुरु",
    "Pune": "पुणे",
    "Hyderabad": "हैदराबाद",
    "Chennai": "चेन्नई",
    "Kolkata": "कोलकाता",
}
_IST = timezone(timedelta(hours=5, minutes=30))
_ENDPOINT = "https://api.open-meteo.com/v1/forecast"


class WeatherError(Exception):
    """A public-safe explanation for an unavailable weather result."""


async def lookup(city: str, language: str) -> tuple[dict, dict]:
    start = time.monotonic()
    name = city.strip().title() if isinstance(city, str) else ""
    if name not in CITIES:
        raise WeatherError("Unsupported city. Choose " + ", ".join(CITIES) + ".")
    lat, lon = CITIES[name]
    params = {
        "latitude": lat,
        "longitude": lon,
        "timezone": "Asia/Kolkata",
        "current": "temperature_2m,rain",
        "forecast_days": 1,
        "temperature_unit": "celsius",
        "precipitation_unit": "mm",
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(5, connect=2)) as client:
            response = await asyncio.wait_for(
                client.get(_ENDPOINT, params=params), timeout=6
            )
            response.raise_for_status()
            current = response.json()["current"]
            temp, rain = current["temperature_2m"], current["rain"]
            interval = current["interval"]
            if not all(
                type(x) in (int, float) and math.isfinite(x) for x in (temp, rain)
            ):
                raise ValueError
            if (
                not -100 <= temp <= 70
                or rain < 0
                or type(interval) is not int
                or interval != 900
            ):
                raise ValueError
            stamp = datetime.fromisoformat(current["time"])
            stamp = (
                stamp.replace(tzinfo=_IST)
                if stamp.tzinfo is None
                else stamp.astimezone(_IST)
            )
            age = (datetime.now(_IST) - stamp).total_seconds()
            if not -900 <= age <= 3600:
                raise WeatherError(
                    "Open-Meteo did not return a current weather estimate."
                )
    except (asyncio.TimeoutError, httpx.TimeoutException):
        raise WeatherError("Open-Meteo request timed out.") from None
    except httpx.HTTPError:
        raise WeatherError("Open-Meteo is unavailable right now.") from None
    except (ValueError, KeyError, TypeError, OverflowError):
        raise WeatherError("Open-Meteo returned incomplete weather data.") from None

    place = "Panaji, Goa" if name == "Goa" else name
    lang = language.lower().split("-")[0]
    if lang == "hi":
        message = (
            f"{_HINDI[name]} में अभी तापमान करीब {temp:g} डिग्री सेल्सियस है। "
            f"पिछले 15 मिनट में अनुमानित बारिश {rain:g} मिलीमीटर है।"
        )
    elif lang == "hinglish":
        message = (
            f"{place} mein abhi lagbhag {temp:g}°C hai. "
            f"Pichhle 15 minute mein estimated baarish {rain:g} mm hai."
        )
    else:
        message = (
            f"It's about {temp:g}°C in {place}. "
            f"Estimated rain over the past 15 minutes is {rain:g} mm."
        )
    payload = {
        "city": name,
        "location": place,
        "message": message,
        "temperature_c": temp,
        "rain_mm": rain,
        "interval_seconds": interval,
        "observed_at": stamp.isoformat(),
        "source": "Open-Meteo",
        "source_url": "https://open-meteo.com/",
        "data_type": "model_estimate",
    }
    meta = {
        "provider": "Open-Meteo",
        "model": "forecast",
        "input_tokens": 0,
        "output_tokens": 0,
        "cost_usd": 0,
        "latency_ms": round((time.monotonic() - start) * 1000),
    }
    return payload, meta
