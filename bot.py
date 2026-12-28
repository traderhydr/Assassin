"""Relay TradingView webhook alerts to a Telegram channel. Standard library only."""
import hmac
import json
import logging
import math
import os
import queue
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_BODY = 4096
log = logging.getLogger("bot")


def _price(data, key):
    try:
        value = float(data[key])
    except (KeyError, TypeError, ValueError):
        raise ValueError(f"{key} must be a number")
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{key} must be a positive number")
    return value


def parse_signal(data):
    """Validate an alert payload. Raise ValueError if it should not be posted."""
    out = {}
    for key in ("symbol", "side", "timeframe", "time"):
        value = str(data.get(key, "")).strip()
        if not value or len(value) > 40 or "{{" in value:
            raise ValueError(f"{key} is missing or invalid")
        out[key] = value
    out["side"] = out["side"].upper()
    if out["side"] not in ("BUY", "SELL"):
        raise ValueError("side must be BUY or SELL")
    entry, sl, tp = (_price(data, k) for k in ("entry", "sl", "tp"))
    ordered = sl < entry < tp if out["side"] == "BUY" else tp < entry < sl
    if not ordered:
        raise ValueError("sl and tp are on the wrong side of entry")
    out.update(entry=entry, sl=sl, tp=tp)
    return out


def format_message(s):
    rr = abs(s["tp"] - s["entry"]) / abs(s["entry"] - s["sl"])
    icon = "🟢" if s["side"] == "BUY" else "🔴"
    return (
        f"{icon} {s['side']} {s['symbol']} ({s['timeframe']})\n"
        f"Entry: {s['entry']:.10g}\n"
        f"Stop loss: {s['sl']:.10g}\n"
        f"Take profit: {s['tp']:.10g}\n"
        f"Risk/reward: 1:{rr:.2f}\n"
        f"Signal time: {s['time']}\n\n"
        "Not financial advice. Trade at your own risk."
    )


def send_telegram(token, chat_id, text, attempts=3):
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=json.dumps({"chat_id": chat_id, "text": text}).encode(),
        headers={"Content-Type": "application/json"},
    )
    for attempt in range(1, attempts + 1):
        try:
            urllib.request.urlopen(request, timeout=10).close()
            return True
        except urllib.error.HTTPError as error:
            log.error("Telegram rejected the message: HTTP %s", error.code)
            if error.code != 429 and error.code < 500:
                return False  # bad token or chat id: retrying will not help
        except OSError as error:
            # The URL holds the token, so log only the error type.
            log.error("Telegram unreachable: %s", type(error).__name__)
        if attempt < attempts:
            time.sleep(2 * attempt)
    return False


def make_handler(secret, outbox):
    seen = set()
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        timeout = 10

        def reply(self, code, text):
            body = text.encode()
            self.send_response(code)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self.reply(200, "ok")

        def do_POST(self):
            if self.path != "/webhook":
                return self.reply(404, "not found")
            try:
                length = int(self.headers.get("Content-Length", 0))
                if not 0 < length <= MAX_BODY:
                    return self.reply(413, "bad body size")
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise ValueError("body must be a JSON object")
                given = str(data.get("secret", "")).encode()
                if not hmac.compare_digest(given, secret.encode()):
                    return self.reply(403, "forbidden")
                signal = parse_signal(data)
            except ValueError as error:
                log.warning("Rejected alert: %s", error)
                return self.reply(400, str(error))
            key = tuple(signal[k] for k in ("symbol", "side", "timeframe", "time"))
            with lock:
                if key in seen:
                    return self.reply(200, "duplicate ignored")
                seen.add(key)
            # TradingView gives up after a few seconds, so send in the background.
            outbox.put(signal)
            self.reply(200, "queued")

    return Handler


def worker(outbox, token, chat_id, log_file):
    while True:
        signal = outbox.get()
        try:
            sent = send_telegram(token, chat_id, format_message(signal))
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(json.dumps({**signal, "sent": sent}) + "\n")
        except Exception:
            log.exception("Could not process signal")
        finally:
            outbox.task_done()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    secret = os.environ["WEBHOOK_SECRET"]
    if len(secret) < 16:
        raise SystemExit("WEBHOOK_SECRET must be at least 16 characters")
    outbox = queue.Queue()
    threading.Thread(
        target=worker,
        args=(outbox, token, chat_id, os.environ.get("SIGNAL_LOG", "signals.jsonl")),
        daemon=True,
    ).start()
    port = int(os.environ.get("PORT", 8000))
    log.info("Listening on port %s", port)
    ThreadingHTTPServer(("0.0.0.0", port), make_handler(secret, outbox)).serve_forever()


if __name__ == "__main__":
    main()
