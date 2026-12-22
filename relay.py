"""Local, single-worker enquiry outbox. Python 3.10+."""
import argparse
import json
import os
import re
import sqlite3
import time
import urllib.request
from urllib.parse import urlsplit


def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.execute("""CREATE TABLE IF NOT EXISTS leads(
        id TEXT PRIMARY KEY, body TEXT NOT NULL,
        state TEXT DEFAULT 'pending', attempts INTEGER DEFAULT 0,
        due REAL DEFAULT 0, error TEXT)""")
    return db


def enqueue(db, item):
    if not isinstance(item, dict) or set(item) != {"id", "email"}:
        raise ValueError("Expected id and email")
    key, email = item["id"], item["email"]
    if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", key):
        raise ValueError("Invalid event id")
    if not isinstance(email, str) or len(email) > 254 or not re.fullmatch(
            r"[^@\s]+@[^@\s.]+\.[^@\s]+", email):
        raise ValueError("Invalid email")
    body = json.dumps(item, sort_keys=True)
    with db:
        row = db.execute("INSERT OR IGNORE INTO leads(id,body) VALUES (?,?)",
                         (key, body))
        if row.rowcount:
            return "queued"
        if db.execute("SELECT body FROM leads WHERE id=?", (key,)).fetchone()[0] != body:
            raise ValueError("Event id already used for different data")
        return "duplicate"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def webhook(url):
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username is not None:
        raise ValueError("Set RELAY_URL to a trusted HTTPS webhook")
    client = urllib.request.build_opener(NoRedirect)

    def send(key, body):
        req = urllib.request.Request(url, data=body.encode(), headers={
            "Content-Type": "application/json", "Idempotency-Key": key})
        with client.open(req, timeout=10) as response:
            if not 200 <= response.status < 300:
                raise OSError("Unexpected status")
    return send


def drain(db, send, now=None):
    now = time.time() if now is None else now
    jobs = db.execute("""SELECT id,body,attempts FROM leads
        WHERE state='pending' AND due<=? ORDER BY rowid LIMIT 100""", (now,)).fetchall()
    for key, body, attempts in jobs:
        attempts += 1
        try:
            send(key, body)
        except OSError as exc:
            state = "failed" if attempts >= 5 else "pending"
            error = type(exc).__name__
        else:
            state, error = "sent", None
        with db:
            db.execute("""UPDATE leads SET state=?, attempts=?, due=?, error=?
                WHERE id=?""", (state, attempts, now + 30 * 2**(attempts-1), error, key))


def status(db):
    return dict(db.execute("SELECT state,count(*) FROM leads GROUP BY state"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="relay.db")
    parser.add_argument("command", choices=["add", "send", "status", "demo"])
    args = parser.parse_args()
    db = connect(":memory:" if args.command == "demo" else args.db)
    try:
        if args.command == "add":
            print(enqueue(db, json.loads(input())))
        elif args.command == "send":
            drain(db, webhook(os.getenv("RELAY_URL", "")))
        elif args.command == "demo":
            item = {"id": "demo-1", "email": "demo@example.org"}
            print(enqueue(db, item), enqueue(db, item))
            drain(db, lambda key, body: print("Mock delivery", key))
        print(json.dumps(status(db)))
    except ValueError as exc:
        parser.error(str(exc))
    finally:
        db.close()


if __name__ == "__main__":
    main()
