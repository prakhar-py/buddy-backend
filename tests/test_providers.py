"""Run with python3 -m unittest tests.test_providers. No credentials or network used."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from backend.integrations import groq as p


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.config = {"GROQ_API_KEY": "fake-key"}
        self.post = AsyncMock()
        env = patch.object(p, "os", SimpleNamespace(getenv=self.config.get))
        transport = patch.object(httpx.AsyncClient, "post", self.post)
        env.start()
        transport.start()
        self.addCleanup(env.stop)
        self.addCleanup(transport.stop)
        self.plan = {
            "intent": "reminder",
            "message": "Suggest a reminder?",
            "title": "Reminder",
            "kind": "task",
            "date": "2027-01-01",
            "time": "17:00",
            "recipient": "Parent",
            "daily": True,
        }

    def reply(self, value, status=200):
        self.post.return_value = httpx.Response(
            status, json=value, request=httpx.Request("POST", "https://example.invalid")
        )

    def completion(self, value):
        self.reply(
            {
                "choices": [{"message": {"content": json.dumps(value)}}],
                "usage": {
                    "prompt_tokens": 300,
                    "completion_tokens": 60,
                    "prompt_tokens_details": {"cached_tokens": 100},
                },
            }
        )

    async def test_direct_spoken_answer(self):
        self.reply(
            {
                "choices": [
                    {"message": {"content": "Museum jao."}, "finish_reason": "stop"}
                ]
            }
        )
        answer, _ = await p.answer("Indoor ideas?", {"language": "hinglish"})
        self.assertEqual(answer, {"intent": "answer", "message": "Museum jao."})
        body = self.post.await_args.kwargs["json"]
        self.assertNotIn("response_format", body)
        self.assertNotIn("tools", body)
        self.assertIn("Hinglish", body["messages"][0]["content"])
        self.reply(
            {
                "choices": [
                    {"message": {"content": "partial"}, "finish_reason": "length"}
                ]
            }
        )
        with self.assertRaises(p.ProviderError):
            await p.answer("Indoor ideas?", {"language": "en"})

    async def test_context_attached_to_both_models(self):
        previous = [
            {"role": "user", "content": "Goa trip"},
            {"role": "assistant", "content": "What dates?"},
        ]
        ctx = {"language": "en", "history": previous}
        self.completion(self.plan)
        await p.plan("Tomorrow", ctx)
        self.assertEqual(
            self.post.await_args.kwargs["json"]["messages"][1:-1], previous
        )
        self.reply(
            {"choices": [{"finish_reason": "stop", "message": {"content": "Goa."}}]}
        )
        await p.answer("Where?", ctx)
        self.assertEqual(
            self.post.await_args.kwargs["json"]["messages"][1:-1], previous
        )

    async def test_plan(self):
        self.completion(self.plan)
        answer, meta = await p.plan(
            "Remind my parent at 5pm daily", {"today": "2027-01-01"}
        )
        self.assertEqual(answer, self.plan)
        self.assertEqual(meta["input_tokens"], 300)
        self.assertEqual(meta["output_tokens"], 60)
        self.assertAlmostEqual(meta["cost_usd"], 0.0000646, places=9)
        self.assertEqual(self.post.await_count, 1)
        args = self.post.await_args
        self.assertEqual(
            args.args[0], "https://api.groq.com/openai/v1/chat/completions"
        )
        body = args.kwargs["json"]
        self.assertNotIn("tools", body)
        self.assertEqual(body["model"], "openai/gpt-oss-20b")
        schema = body["response_format"]["json_schema"]
        self.assertTrue(schema["strict"])
        self.assertFalse(schema["schema"]["additionalProperties"])
        self.assertEqual(set(schema["schema"]["required"]), set(self.plan))

    async def test_invalid_plan_rejected(self):
        for bad in (
            {"date": "2027-02-30"},
            {"time": "24:00"},
            {"daily": "false"},
            {"extra": "path"},
            {"intent": "execute"},
            {"message": "  "},
        ):
            self.completion({**self.plan, **bad})
            with self.assertRaises(p.ProviderError):
                await p.plan("test", {})

    async def test_image(self):
        product = {
            "title": "Shoe",
            "brand": "Brand",
            "price_paise": 249900,
            "sku": "CODE-01",
        }
        label = {k: v for k, v in product.items() if k != "price_paise"}
        self.completion({**label, "price_text": "₹2,499"})
        parsed, meta = await p.read_product(b"\xff\xd8\xffdummy")
        self.assertEqual(parsed, product)
        body = self.post.await_args.kwargs["json"]
        self.assertEqual(body["model"], "qwen/qwen3.8-27b")
        self.assertEqual(meta["cost_usd"], 0.00048)
        uri = body["messages"][1]["content"][1]["image_url"]["url"]
        self.assertTrue(uri.startswith("data:image/jpeg;base64,"))
        fields = body["response_format"]["json_schema"]["schema"]["properties"]
        self.assertIn("price_text", fields)
        self.assertNotIn("price_paise", fields)
        for raw, expected in [
            ("6999rs", 699900),
            ("₹6,999", 699900),
            ("₹69.99", 6999),
            ("$69.99", 0),
            ("", 0),
        ]:
            self.completion({**label, "price_text": raw})
            parsed, _ = await p.read_product(b"\xff\xd8\xffdummy")
            self.assertEqual(parsed["price_paise"], expected)
        for price in (-1, True, 6999):
            self.completion({**label, "price_text": price})
            with self.assertRaises(p.ProviderError):
                await p.read_product(b"\x89PNG\r\n\x1a\ndummy")

    async def test_india_context_and_foreign_currency_guard(self):
        for language in ("en", "hi", "hinglish"):
            self.reply(
                {
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"content": "It costs $69.99."},
                        }
                    ]
                }
            )
            reply, _ = await p.answer("How much?", {"language": language})
            self.assertNotIn("69.99", reply["message"])
            self.assertNotIn("$", reply["message"])
            self.assertIn(
                "INR", self.post.await_args.kwargs["json"]["messages"][0]["content"]
            )
        self.completion({**self.plan, "message": "It costs 69.99 USD."})
        plan, _ = await p.plan("How much?", {"language": "en"})
        self.assertEqual(plan["intent"], "clarify")
        self.assertIn("rupees", plan["message"])

    async def test_no_request_if_missing_key_or_invalid_media(self):
        self.config.clear()
        with self.assertRaises(p.ProviderError):
            await p.plan("hello", {})
        with self.assertRaises(p.ProviderError):
            await p.read_product(b"bad input")
        with self.assertRaises(p.ProviderError):
            await p.transcribe(b"bad input", "clip.txt")
        self.post.assert_not_called()

    async def test_audio(self):
        self.reply({"text": " shopping mode on ", "duration": 1.2})
        text, meta = await p.transcribe(b"sample", "private-name.M4A")
        self.assertEqual(text, "shopping mode on")
        self.assertEqual(
            self.post.await_args.kwargs["files"]["file"], ("clip.m4a", b"sample")
        )
        self.assertEqual(meta["duration_s"], 1.2)
        self.assertAlmostEqual(meta["cost_usd"], 10 * 0.04 / 3600, places=9)
        for transcript in ("", "mmmmm", "[background noise]", "noiisse"):
            self.reply({"text": transcript, "duration": 1.2})
            text, meta = await p.transcribe(b"silence", "clip.wav")
            self.assertEqual(text, "")
            self.assertEqual(meta["duration_s"], 1.2)

    async def test_whisper_scores_require_consistent_evidence(self):
        weak = {"no_speech_prob": 0.95, "avg_logprob": -1.8}
        real = {"no_speech_prob": 0.02, "avg_logprob": -0.25}
        for segments, expected in [
            ([weak], ""),
            ([real, weak], "हाँ"),
            ([real], "हाँ"),
            ([], "हाँ"),
        ]:
            self.reply({"text": "हाँ", "segments": segments})
            text, _ = await p.transcribe(b"sample", "clip.wav")
            self.assertEqual(text, expected)

    async def test_audit_only_returns_nonoverlapping_submitted_ids(self):
        records = [{"id": i} for i in "abcd"]
        proposed = [
            {"keep_id": a, "duplicate_id": b, "reason": "same fact"}
            for a, b in ("aa", "ax", "ab", "ba", "bc", "cd")
        ]
        self.completion({"proposals": proposed})
        pairs, meta = await p.audit(records, [{"id": "x"}])
        self.assertEqual(pairs, [proposed[2], proposed[5]])
        self.assertEqual(meta["model"], "openai/gpt-oss-120b")
        self.assertEqual(records, [{"id": i} for i in "abcd"])

    async def test_safe_errors(self):
        self.reply({"error": "confidential"}, 429)
        with self.assertRaisesRegex(p.ProviderError, "HTTP 429") as failure:
            await p.plan("confidential", {})
        self.assertNotIn("confidential", str(failure.exception))
        self.post.side_effect = httpx.ReadTimeout("confidential")
        with self.assertRaisesRegex(p.ProviderError, "timed out"):
            await p.plan("confidential", {})

    async def test_unknown_pricing(self):
        self.config["GROQ_MODEL"] = "another-model"
        self.completion(self.plan)
        _, meta = await p.plan("hello", {})
        self.assertEqual(meta["model"], "another-model")
        self.assertIsNone(meta["cost_usd"])


if __name__ == "__main__":
    unittest.main()
