# Lead Relay OSS

![Tests](https://github.com/Sohelamin17/lead-relay-oss/actions/workflows/tests.yml/badge.svg) ![v0.1.0 coverage](https://img.shields.io/badge/v0.1.0_coverage-78%25-116b58)

[Try the interactive demo](https://sohelamin17.github.io/lead-relay-oss/) · [Integration guide](API.md) · [Roadmap](ROADMAP.md) · [Feedback](https://github.com/Sohelamin17/lead-relay-oss/issues/new/choose)

The demo simulates delivery locally. The Python worker handles real requests. Set a separate database per destination. See [Contributing](CONTRIBUTING.md) and [Security](SECURITY.md).

[![Deploy static demo to Netlify](https://www.netlify.com/img/deploy/button.svg)](https://app.netlify.com/start/deploy?repository=https://github.com/Sohelamin17/lead-relay-oss)

Optional deployment requires a Netlify account. Choose a free plan only, skip paid options and never add provider tokens. For GitHub Pages see [deployment steps](API.md).

A small SQLite outbox for forwarding form enquiries to one HTTPS webhook.
When a form retries the same event, Lead Relay queues it once. If the
destination times out, the next worker run can retry it after a delay.

## Try it offline

Use Python 3.10 or newer. All imports come from the standard library.

```sh
python relay.py demo
python -m unittest -v
```

The demo runs in memory. Expect one queued event, one duplicate and one mock delivery.

## Connect a test form

Run from the same directory each time. On Linux or macOS use a private
directory and restrict permissions before creating the database.

```sh
umask 077
echo '{"id":"contact-001","email":"test@example.org"}' | python relay.py add
python relay.py status
# Set RELAY_SECRET (32+ random characters) and RELAY_URL securely in the environment before sending.
python relay.py send
```

Use a stable event ID per submission (1–80 ASCII letters, digits, hyphens or
underscores, case-sensitive). Reusing an ID
with a changed payload raises an error. Email validation is a basic format check.
The receiver gets a JSON POST with the same two fields and an Idempotency-Key
header equal to the ID. Return a 2xx response after accepting it.

## Operating limits

- Run one sender at a time. Each invocation processes up to 100 due records.
  Schedule repeated runs yourself. Network and HTTP failures retry after
  30, 60, 120 and 240 seconds at the earliest. After attempt five, inspect
  failed records locally using the query below. There is no automatic replay.
- A crash after remote acceptance can cause redelivery. The receiver must
  deduplicate by event ID. Redirects are disabled.
- This is an early prototype. Use synthetic data for evaluation. SQLite stores
  addresses in plaintext indefinitely, including sent events. Protect the
  database and backups. Removing rows also removes duplicate history.
  Configure only a trusted endpoint. Webhook signing is required. See API.md before connecting external services.

```sql
SELECT id, attempts, error FROM leads WHERE state = 'failed';
```

## Contributing

Open an issue with a minimal synthetic example and expected behavior. For
changes, include a regression test and run the offline suite. Never attach
real leads, databases, credentials or private URLs.

Released under the MIT License.
