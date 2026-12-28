"""Local, single-worker enquiry outbox. Python 3.10+."""
import argparse
import json
import os
import re
import sqlite3
import time
import sys
from adapters import AmbiguousDeliveryError, PermanentDeliveryError, destination, export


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


def webhook(url):
    if not url.startswith("https://"):
        raise ValueError("Expected HTTPS")
    return destination("webhook", url)


def drain(db, send, now=None):
    now = time.time() if now is None else now
    jobs = db.execute("""SELECT id,body,attempts FROM leads
        WHERE state='pending' AND due<=? ORDER BY rowid LIMIT 100""", (now,)).fetchall()
    for key, body, attempts in jobs:
        # Commit 'sending' ownership before external I/O so crashes leave a visible hold.
        with db:
            claimed = db.execute("""UPDATE leads SET state='sending', attempts=attempts+1
                WHERE id=? AND state='pending' AND due<=? AND attempts=?""",
                                 (key, now, attempts)).rowcount
        if not claimed:
            continue
        attempts += 1
        try:
            send(key, body)
        except PermanentDeliveryError as exc:
            state = "failed"
            error = type(exc).__name__
        except AmbiguousDeliveryError as exc:
            state = "review"
            error = type(exc).__name__
        except OSError as exc:
            state = "failed" if attempts >= 5 else "pending"
            error = type(exc).__name__
        else:
            state, error = "sent", None
        with db:
            db.execute("""UPDATE leads SET state=?, due=?, error=?
                WHERE id=? AND state='sending' AND attempts=?""",
                       (state, now + 30 * 2**(attempts - 1), error, key, attempts))


def reconcile(db, key, decision, now=None):
    if decision not in ("delivered", "not-delivered"):
        raise ValueError("Decision must be delivered or not-delivered")
    now = time.time() if now is None else now
    with db:
        row = db.execute("SELECT state,attempts FROM leads WHERE id=?", (key,)).fetchone()
        if not row or row[0] not in ("sending", "review", "failed"):
            raise ValueError("Row is not in a held/failed state")
        if decision == "not-delivered" and row[1] >= 5:
            raise ValueError("Retry budget exhausted")
        next_state = "sent" if decision == "delivered" else "pending"
        db.execute("UPDATE leads SET state=?, due=?, error=NULL WHERE id=?", (next_state, now, key))
    return next_state


def status(db):
    return dict(db.execute("SELECT state,count(*) FROM leads GROUP BY state"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="relay.db")
    parser.add_argument("--fail-on-error", action="store_true")
    parser.add_argument("command", choices=["add", "send", "status", "demo", "csv", "reconcile"])
    parser.add_argument("extra", nargs="*")
    args = parser.parse_args()
    db = connect(":memory:" if args.command == "demo" else args.db)
    try:
        if args.command == "add":
            print(enqueue(db, json.loads(input())))
        elif args.command == "send":
            kind = os.getenv("RELAY_TARGET", "webhook")
            sender = destination(kind)
            with db:
                db.execute("CREATE TABLE IF NOT EXISTS config (id INTEGER PRIMARY KEY, target TEXT)")
                db.execute("INSERT OR IGNORE INTO config VALUES (1,?)", (kind,))
                if db.execute("SELECT target FROM config WHERE id=1").fetchone()[0] != kind:
                    raise ValueError("Use a separate database per destination")
            drain(db, sender)
        elif args.command == "reconcile":
            if len(args.extra) != 2:
                raise ValueError("Usage: reconcile <id> <delivered|not-delivered>")
            print(json.dumps({"id": args.extra[0], "state": reconcile(db, args.extra[0], args.extra[1])}))
            return
        elif args.command == "csv":
            export(db, sys.stdout)
            return
        elif args.command == "demo":
            item = {"id": "demo-1", "email": "demo@example.org"}
            print(enqueue(db, item), enqueue(db, item))
            drain(db, lambda key, body: print("Mock delivery", key))
        summary = status(db)
        print(json.dumps(summary))
        if args.fail_on_error and any(summary.get(s, 0) > 0 for s in ("failed", "review", "sending")):
            sys.exit(1)
    except ValueError as exc:
        parser.error(str(exc))
    finally:
        db.close()


if __name__ == "__main__":
    main()
