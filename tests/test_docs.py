"""Exercise public demo behavior in its own process, independent of private API tests."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def canonical(value):
    # FastAPI and Pydantic versions differ in how they spell these optional defaults.
    if isinstance(value, list):
        return [canonical(item) for item in value]
    if isinstance(value, dict):
        return {
            key: canonical(item)
            for key, item in value.items()
            if not (key == "additionalProperties" and item is True)
            and not (key == "contentMediaType" and item == "application/octet-stream")
        }
    return value


class PublicDemoTests(unittest.TestCase):
    def test_public_api_and_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = json.loads(
                subprocess.check_output(
                    [
                        sys.executable,
                        "-B",
                        "-c",
                        """
from unittest.mock import patch
import json
from fastapi.testclient import TestClient
with patch("dotenv.load_dotenv",return_value=False):
    from backend.app import app
    with TestClient(app) as client:
        assert client.get("/api/v1/capabilities").status_code == 200
        assert client.post("/api/v1/turn", json={"intent":"shopping_start"}).status_code == 200
        assert client.post("/api/v1/turn", json={"language":"es"}).status_code == 422
        print(json.dumps(client.get("/openapi.json").json()))
""",
                    ],
                    cwd=ROOT,
                    env={
                        **os.environ,
                        "BUDDY_DATA_DIR": tmp,
                        "BUDDY_PUBLIC_DEMO": "1",
                        "BUDDY_TOKEN": "dummy-token-for-public-test",
                        "NIGHTLY_SESSION": "",
                        "USD_INR": "90",
                    },
                )
            )
            self.assertTrue((Path(tmp) / "public-demo" / "buddy.sqlite3").is_file())
            self.assertFalse((Path(tmp) / "buddy.sqlite3").exists())
        self.assertNotIn("securitySchemes", spec["components"])
        for operations in spec["paths"].values():
            for op in operations.values():
                self.assertNotIn("security", op)
                self.assertIn(
                    "example", op["responses"]["200"]["content"]["application/json"]
                )
                content = op.get("requestBody", {}).get("content", {})
                if "application/json" in content:
                    self.assertTrue(content["application/json"]["examples"])
        snapshot = json.loads((ROOT / "docs" / "openapi.json").read_text())
        for document in (snapshot, spec):
            # These framework defaults are unused because Buddy has a custom 422 response.
            for schema in ("HTTPValidationError", "ValidationError"):
                document["components"]["schemas"].pop(schema, None)
        self.assertEqual(
            canonical(snapshot),
            canonical(spec),
            "Refresh docs/openapi.json after API changes.",
        )
