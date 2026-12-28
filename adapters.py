"""Explicitly configured HTTPS sinks. No credentials are read by the demo."""
import csv
import hashlib
import hmac
import json
import os
import re
import time
import urllib.error
import urllib.request
from urllib.parse import quote, urlsplit


class PermanentDeliveryError(OSError):
    """HTTP 4xx permanent rejection (excluding 429). Do not blindly retry."""


class AmbiguousDeliveryError(OSError):
    """HTTP 5xx or ambiguous post-dispatch state. Hold for operator review."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def required(name, pattern=None):
    value = os.environ.get(name, "")
    if not value or not re.fullmatch(pattern or r"[!-~]+", value):
        raise ValueError("Missing or invalid " + name)
    return value


def signature(secret, timestamp, data):
    return hmac.new(secret.encode(), timestamp.encode() + b"." + data,
                    hashlib.sha256).hexdigest()


def verify(secret, timestamp, data, digest):
    if not secret or not re.fullmatch(r"[0-9]{1,12}", timestamp):
        return False
    return (abs(time.time() - int(timestamp)) <= 300 and
            bool(re.fullmatch("[0-9a-f]{64}", digest)) and
            hmac.compare_digest(signature(secret, timestamp, data), digest))


def destination(kind, endpoint=None):
    token = None
    if kind == "webhook":
        url = endpoint or required("RELAY_URL")
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname or parts.username is not None:
            raise ValueError("Expected trusted HTTPS URL")
        secret = required("RELAY_SECRET")
        if len(secret) < 32:
            raise ValueError("Use a random secret of at least 32 characters")
    elif kind == "sheets":
        sheet = required("SHEET_ID", "[a-zA-Z0-9_-]+")
        token = required("GOOGLE_TOKEN")
        url = ("https://sheets.googleapis.com/v4/spreadsheets/" + sheet +
               "/values/" + quote("Leads!A:B", safe="") + ":append?valueInputOption=RAW")
    elif kind == "telegram":
        bot = required("BOT_TOKEN", "[0-9]+:[A-Za-z0-9_-]+")
        chat = required("CHAT_ID", "-?[0-9]+")
        url = f"https://api.telegram.org/bot{bot}/sendMessage"
    elif kind == "whatsapp":
        if required("WA_OPT_IN") != "confirmed":
            raise ValueError("Confirm consent and active service window")
        version = required("WA_VERSION", r"v[0-9]+\.[0-9]+")
        phone = required("WA_PHONE_ID", "[0-9]+")
        recipient = required("WA_TO", "[0-9]{7,15}")
        token = required("WA_TOKEN")
        url = f"https://graph.facebook.com/{version}/{phone}/messages"
    else:
        raise ValueError("Unknown destination")
    client = urllib.request.build_opener(NoRedirect)

    def send(key, body):
        headers = {"Content-Type": "application/json", "Idempotency-Key": key}
        if token:
            headers["Authorization"] = "Bearer " + token
        text = "New enquiry " + key
        if kind == "telegram":
            body = json.dumps({"chat_id": chat, "text": text})
        elif kind == "whatsapp":
            body = json.dumps({"messaging_product": "whatsapp", "to": recipient,
                               "type": "text", "text": {"body": text}})
        elif kind == "sheets":
            body = json.dumps({"values": [[key, json.loads(body)["email"]]]})
        data = body.encode()
        if kind == "webhook":
            stamp = str(int(time.time()))
            headers.update({"X-Relay-Time": stamp,
                            "X-Relay-Signature": signature(secret, stamp, data)})
        req = urllib.request.Request(url, data=data, headers=headers)
        try:
            with client.open(req, timeout=10) as response:
                if not 200 <= response.status < 300:
                    raise AmbiguousDeliveryError("Unsuccessful delivery")
                if kind != "webhook":
                    try:
                        result = json.load(response)
                        if not isinstance(result, dict) or not result.get(
                                {"telegram": "ok", "whatsapp": "messages", "sheets": "updates"}[kind]):
                            raise AmbiguousDeliveryError("Provider rejected request")
                    except ValueError:
                        raise AmbiguousDeliveryError("Malformed response") from None
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                raise OSError("RateLimited") from exc
            if exc.code in (400, 401, 403, 404, 422):
                raise PermanentDeliveryError("HTTP " + str(exc.code)) from exc
            raise AmbiguousDeliveryError("HTTP " + str(exc.code)) from exc
    return send


def export(db, stream):
    writer = csv.writer(stream)
    writer.writerow(["id", "email", "state", "attempts"])
    for key, body, state, attempts in db.execute("SELECT id,body,state,attempts FROM leads"):
        row = [key, json.loads(body)["email"], state, str(attempts)]
        writer.writerow(["'" + x if x.startswith(("=", "-", "+", "@")) else x for x in row])
