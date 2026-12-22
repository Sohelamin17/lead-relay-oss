# Delivery guide

## One-click demo deployment

[Open the hosted demo](https://sohelamin17.github.io/lead-relay-oss/). For automatic redeployment on each push after initial setup, follow these steps.


[Create a fork](https://github.com/Sohelamin17/lead-relay-oss/fork).
In the public fork choose Settings → Pages → Deploy from a branch → main → / (root)
and click Save. Only the static simulator runs on Pages. Never publish a database or
credentials. You can also open index.html directly. The demo cannot access a real queue.

## Local worker

Use Python 3.10+ or Docker. A form handler should generate an opaque event ID once,
store it across retries and call the following with an application-owned database.

```python
import relay
db = relay.connect("forms.db")
try:
    print(relay.enqueue(db, {"id":"evt_42", "email":"demo@example.org"}))
    print(relay.status(db))
finally:
    db.close()
```

enqueue returns queued or duplicate. A conflicting payload or invalid input raises
ValueError. The CLI reads one JSON object per add. Example for a school enquiry:

```sh
umask 077
echo '{"id":"evt_42","email":"demo@example.org"}' | python relay.py --db forms.db add
python relay.py --db forms.db csv > report.csv
python relay.py --db forms.db status
```

CSV includes all records with formula-like prefixes escaped. Keep exports private.
Select a destination using RELAY_TARGET. Inject its environment variables from
your local secret manager. Run `python relay.py --db forms.db send` periodically
with no overlapping runs. Each run handles up to 100 due items. Check status
afterwards since transport errors are recorded in SQLite and do not imply a nonzero exit.
Each database binds to a target type on first send. Keep endpoint and recipient
fixed too. To notify a team and write a sheet, explicitly enqueue in two databases.
There is no atomic fan-out. Retries can duplicate remote records or notifications.

| RELAY_TARGET | Required variables | Effect |
| --- | --- | --- |
| webhook (default) | RELAY_URL, RELAY_SECRET | HTTPS POST of id and email to a trusted receiver |
| sheets | SHEET_ID, GOOGLE_TOKEN | Append ID and email to columns A:B on a tab named Leads. Enable Sheets API, grant edit access and supply an OAuth token with spreadsheet write scope. Refresh externally. |
| telegram | BOT_TOKEN, CHAT_ID | A bot with access to the specified chat posts only the event ID with a short label. Start the bot in that chat first. |
| whatsapp | WA_VERSION, WA_PHONE_ID, WA_TOKEN, WA_TO, WA_OPT_IN | Supply a supported Graph version including v, sender phone number ID, messaging token and consenting recipient in international digits. Set WA_OPT_IN to confirmed only after verifying consent and an open customer service window. Sends a text alert with the event ID. |

Provider acceptance does not guarantee delivery. No template sending or automatic
window checks. Use fictional data only until you review privacy, provider rules
and fees. Do not enable paid delivery for a zero-budget trial. Run demo instead.

## Receiving webhooks

Expect JSON POST with Idempotency-Key equal to the ID. X-Relay-Time contains
Unix seconds. X-Relay-Signature is lowercase HMAC-SHA256 hex over the ASCII
timestamp, a period and the unmodified request bytes. Use a different random
secret per endpoint. Check before parsing, then persist by event ID before
returning 2xx. Reject reused IDs with changed data. Example receiver logic:

```python
import json
from adapters import verify
def receive(headers, raw, secret, persist_once):
    if not verify(secret, headers["X-Relay-Time"], raw, headers["X-Relay-Signature"]):
        return 401
    event = json.loads(raw)
    if event["id"] != headers["Idempotency-Key"]:
        return 400
    persist_once(event)
    return 204
```

Allow at most five minutes of clock skew. Handle missing headers and invalid
JSON as 400. Deduplicate even valid signatures to avoid replay.

## Docker

```sh
docker build -t lead-relay .
docker run --rm lead-relay demo
echo '{"id":"evt_42","email":"demo@example.org"}' | docker run --rm -i -v leads:/data lead-relay add
docker run --rm -v leads:/data lead-relay status
# Only with an approved test endpoint and credentials already configured
docker run --rm -v leads:/data -e RELAY_URL -e RELAY_SECRET lead-relay send
```

The named volume retains plaintext data. Keep it on a trusted machine.
