import tempfile
import unittest
from unittest.mock import Mock
import relay


class Outbox(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = folder.name + "/queue.db"
        self.db = relay.connect(self.path)
        self.addCleanup(self.db.close)
        self.item = dict(id="form-1", email="test@example.org")
        relay.enqueue(self.db, self.item)

    def test_duplicate(self):
        self.assertEqual(relay.enqueue(self.db, self.item), "duplicate")

    def test_conflict(self):
        with self.assertRaises(ValueError):
            relay.enqueue(self.db, dict(self.item, email="new@example.org"))

    def test_validation(self):
        for change in [dict(email="oops"), dict(id="a b"), dict(extra=True)]:
            with self.assertRaises(ValueError):
                relay.enqueue(self.db, dict(self.item, **change))

    def test_restart(self):
        self.db.close()
        db = relay.connect(self.path)
        self.addCleanup(db.close)
        send = Mock()
        relay.drain(db, send)
        relay.drain(db, send)
        send.assert_called_once()
        self.assertEqual(send.call_args.args[0], "form-1")

    def test_backoff(self):
        send = Mock(side_effect=[TimeoutError(), None])
        for t in [0, 29, 30]:
            relay.drain(self.db, send, t)
        self.assertEqual(send.call_count, 2)
        self.assertEqual(relay.status(self.db), {"sent": 1})

    def test_failure_limit(self):
        send = Mock(side_effect=OSError("sensitive"))
        for t in range(0, 6000, 1000):
            relay.drain(self.db, send, t)
        self.assertEqual(send.call_count, 5)
        self.assertEqual(self.db.execute("SELECT state,error FROM leads").fetchone(),
                         ("failed", "OSError"))

    def test_https(self):
        with self.assertRaises(ValueError):
            relay.webhook("http://example.org")

    def test_pre_dispatch_sending_claim_and_reconcile(self):
        def crash_mid_send(key, body):
            row = self.db.execute("SELECT state,attempts FROM leads WHERE id=?", (key,)).fetchone()
            self.assertEqual(row, ("sending", 1))
            raise relay.AmbiguousDeliveryError("503")
        relay.drain(self.db, crash_mid_send, 0)
        self.assertEqual(self.db.execute("SELECT state FROM leads WHERE id='form-1'").fetchone()[0], "review")
        self.assertEqual(relay.reconcile(self.db, "form-1", "delivered", 10), "sent")

    def test_permanent_4xx_stops_immediately(self):
        send = Mock(side_effect=relay.PermanentDeliveryError("HTTP 401"))
        relay.drain(self.db, send, 0)
        send.assert_called_once()
        self.assertEqual(self.db.execute("SELECT state,attempts FROM leads WHERE id='form-1'").fetchone(), ("failed", 1))
