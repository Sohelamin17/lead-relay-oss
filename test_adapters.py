import io
import json
import os
import unittest
from unittest.mock import patch
import adapters
import relay


class Delivery(unittest.TestCase):
    @patch.dict(os.environ, dict(RELAY_URL="https://example.org", RELAY_SECRET="a"*32,
        SHEET_ID="demo", GOOGLE_TOKEN="fake", BOT_TOKEN="123:sample", CHAT_ID="-10",
        WA_OPT_IN="confirmed", WA_VERSION="v1.0", WA_PHONE_ID="123", WA_TO="12345678",
        WA_TOKEN="fake"), clear=True)
    @patch("urllib.request.build_opener")
    def test_requests(self, build):
        body = '{"id":"demo","email":"demo@example.org"}'
        client = build.return_value
        for kind, field in zip(["webhook", "sheets", "telegram", "whatsapp"],
                               ["", "updates", "ok", "messages"]):
            response = client.open.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = json.dumps({field: True})
            send = adapters.destination(kind)
            send("demo", body)
            req = client.open.call_args.args[0]
            if kind == "webhook":
                ts = req.headers["X-relay-time"]
                sig = req.headers["X-relay-signature"]
                self.assertTrue(adapters.verify("a"*32, ts, req.data, sig))
                self.assertFalse(adapters.verify("a"*32, ts, b"modified", sig))
                self.assertFalse(adapters.verify("a"*32, "1", req.data, sig))
            elif kind == "sheets":
                self.assertEqual(json.loads(req.data)["values"], [["demo","demo@example.org"]])
                self.assertIn("RAW", req.full_url)
            else:
                self.assertNotIn(b"@", req.data)
            response.status = 429
            with self.assertRaises(OSError):
                send("demo", body)
        response.status = 200
        response.read.return_value = "{}"
        with self.assertRaises(OSError):
            send("demo", body)

    @patch.dict(os.environ, {}, clear=True)
    def test_defaults(self):
        for kind in ("telegram", "whatsapp", "sheets", "webhook", "other"):
            with self.assertRaises(ValueError):
                adapters.destination(kind)

    def test_csv(self):
        db = relay.connect(":memory:")
        self.addCleanup(db.close)
        relay.enqueue(db, dict(id="-1", email="=x@example.org"))
        out = io.StringIO()
        adapters.export(db, out)
        self.assertIn("'-1,'=x@example.org", out.getvalue())
