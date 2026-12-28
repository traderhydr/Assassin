import json
import queue
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import bot

SECRET = "test-secret-0123456789"
GOOD = {"secret": SECRET, "symbol": "BTCUSDT", "side": "buy", "timeframe": "15",
        "time": "2026-01-01T00:00:00Z", "entry": "100", "sl": "95", "tp": "110"}


class BotTest(unittest.TestCase):
    def setUp(self):
        self.outbox = queue.Queue()
        handler = bot.make_handler(SECRET, self.outbox)
        handler.log_message = lambda *args: None
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def post(self, payload):
        url = f"http://127.0.0.1:{self.server.server_port}/webhook"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(url, json.dumps(payload).encode(), timeout=5) as r:
                return r.status
        except urllib.error.HTTPError as error:
            return error.code

    def test_good_signal_queued_once(self):
        self.assertEqual(self.post(GOOD), 200)
        self.assertEqual(self.post(GOOD), 200)
        self.assertEqual(self.outbox.qsize(), 1)
        self.assertIn("Risk/reward: 1:2.00", bot.format_message(self.outbox.get()))

    def test_wrong_secret(self):
        self.assertEqual(self.post({**GOOD, "secret": "nope"}), 403)

    def test_bad_signals(self):
        for change in ({"sl": "105"}, {"side": "hold"}, {"entry": "nan"},
                       {"symbol": "{{ticker}}"}, {"side": "sell"}):
            self.assertEqual(self.post({**GOOD, **change}), 400, change)
        self.assertTrue(self.outbox.empty())


if __name__ == "__main__":
    unittest.main()
