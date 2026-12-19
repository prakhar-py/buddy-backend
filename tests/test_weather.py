"""No external network calls. Each successful lookup uses exactly one mocked GET."""

from datetime import datetime, timedelta
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

import httpx

from backend.integrations import weather


class WeatherTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.get = AsyncMock()
        transport = patch.object(httpx.AsyncClient, "get", self.get)
        transport.start()
        self.addCleanup(transport.stop)
        self.now = datetime.now(weather._IST).replace(
            tzinfo=None, second=0, microsecond=0
        )
        self.current = {
            "time": self.now.isoformat(timespec="minutes"),
            "interval": 900,
            "temperature_2m": 28.3,
            "rain": 0.4,
        }

    def respond(self, current, status=200):
        self.get.return_value = httpx.Response(
            status,
            json={"current": current},
            request=httpx.Request("GET", "https://example.invalid"),
        )

    async def test_single_live_request(self):
        self.respond(self.current)
        data, meta = await weather.lookup(" goa ", "en-IN")
        self.get.assert_awaited_once()
        req = self.get.await_args
        self.assertEqual(req.args[0], "https://api.open-meteo.com/v1/forecast")
        self.assertEqual(req.kwargs["params"]["latitude"], weather.CITIES["Goa"][0])
        self.assertEqual(req.kwargs["params"]["timezone"], "Asia/Kolkata")
        self.assertEqual(data["source_url"], "https://open-meteo.com/")
        self.assertEqual(data["city"], "Goa")
        self.assertIn("Panaji", data["message"])
        self.assertIn("28.3", data["message"])
        self.assertEqual(data["rain_mm"], 0.4)
        self.assertTrue(data["observed_at"].endswith("+05:30"))
        self.assertEqual(meta["cost_usd"], 0)

    async def test_languages_and_no_cache(self):
        self.respond({**self.current, "rain": 0})
        first, _ = await weather.lookup("Bengaluru", "hi")
        self.respond({**self.current, "rain": 1.1})
        second, _ = await weather.lookup("Bengaluru", "hinglish")
        self.assertIn("बेंगलुरु", first["message"])
        self.assertIn("Bengaluru mein", second["message"])
        self.assertEqual(second["rain_mm"], 1.1)
        self.assertEqual(self.get.await_count, 2)

    async def test_city_allowlist(self):
        with self.assertRaises(weather.WeatherError):
            await weather.lookup("somewhere else", "en")
        self.get.assert_not_called()

    async def test_bad_or_old_weather_has_no_fake_fallback(self):
        old = (self.now - timedelta(hours=2)).isoformat()
        for bad in (
            {"temperature_2m": None},
            {"rain": -1},
            {"time": old},
            {"interval": 3600},
            {"temperature_2m": "25"},
        ):
            self.respond({**self.current, **bad})
            with self.assertRaises(weather.WeatherError):
                await weather.lookup("Pune", "hi")
        self.respond({}, 503)
        with self.assertRaises(weather.WeatherError):
            await weather.lookup("Pune", "hi")
        self.get.side_effect = httpx.ReadTimeout("private detail")
        with self.assertRaisesRegex(weather.WeatherError, "timed out"):
            await weather.lookup("Pune", "hi")
