"""Private inbox. HTTP clients can submit feedback, only SSH can exchange records."""
from contextlib import closing
from dataclasses import dataclass
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import re
import sqlite3
import sys
import time

HOME = Path.home() / ".local/state/sreestack-inbox"
CONFIG = Path.home() / ".config/sreestack/inbox-host"
LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"


@dataclass(frozen=True)
class Destination:
    dns: str

    def __post_init__(self):
        if not re.fullmatch(rf"{LABEL}\.{LABEL}\.ts\.net", self.dns):
            raise ValueError("Expected a Tailscale DNS name in inbox-host")

    @property
    def peer(self):
        return self.dns.split(".", 1)[0]

    @property
    def host(self):
        return self.dns + ":10443"

    @property
    def url(self):
        return "https://" + self.host


def destination():
    try:
        return Destination(CONFIG.read_text().strip())
    except FileNotFoundError:
        raise ValueError(f"Private inbox not configured. Set {CONFIG}") from None


PORT = 18437
WEB_FILES = {
    "inbox.html": "text/html; charset=utf-8",
    "components.html": "text/html; charset=utf-8",
    "inbox.css": "text/css",
    "components.js": "text/javascript",
    "inbox.js": "text/javascript",
    "gallery.js": "text/javascript",
}
MEDIA_SUFFIX = re.compile(r"\.(png|jpg|jpeg|webp|avif|gif|mp4|webm|mov)")
MEDIA = re.compile(r"[a-f0-9]{16,64}" + MEDIA_SUFFIX.pattern)


def pictures(item):
    yield from item.get("pictures", {}).get("images", [])
    for field in ("options", "results"):
        yield from (entry for entry in item.get(field, []) if entry.get("image"))


def visual_files(folder, group, identity):
    root = folder.parent / "visuals" / group
    extra = root / identity
    if extra.resolve().parent == folder.parent.resolve() / "visuals" / group and extra.is_dir() and not extra.is_symlink():
        for path in sorted(extra.iterdir()):
            if path.is_file() and not path.is_symlink() and (
                    path.name == "reply.txt" or MEDIA_SUFFIX.fullmatch(path.suffix.lower())):
                yield path


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def database():
    db = sqlite3.connect(HOME / "inbox.sqlite")
    return db


def schema(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS programs(name TEXT PRIMARY KEY, data TEXT, synced INTEGER);
        CREATE TABLE IF NOT EXISTS seen(name TEXT, key TEXT, PRIMARY KEY(name,key));
        CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY, name TEXT, payload TEXT, sent INTEGER);
    """)


def machine(data):
    match = re.search(r"(?:t3-thread://v2|/threads)/([^/\s)]+)/", str(data["chief"]))
    return match and match[1]


def exchange(db, name, data, delivered):
    schema(db)
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = data and db.execute("SELECT data FROM programs WHERE name=?", (name,)).fetchone()
        owner = machine(json.loads(row[0])) if row else None
        if owner and machine(data) != owner:
            raise ValueError(f"{name} belongs to another machine. Create this program with another --slug")
        db.executemany("UPDATE messages SET sent=1 WHERE name=? AND id=?", [(name, i) for i in delivered])
        if data is None:
            return []
        db.execute("INSERT OR REPLACE INTO programs VALUES(?,?,?)", (name, json.dumps(data), int(time.time())))
        current = {key for _, _, key in items(data)}
        pending = []
        for identity, payload in db.execute("SELECT id,payload FROM messages WHERE name=? AND sent=0 ORDER BY rowid", (name,)).fetchall():
            message = json.loads(payload)
            if message["key"] in current:
                pending.append(message)
            else:
                db.execute("UPDATE messages SET sent=-1 WHERE id=?", (identity,))
        return pending


def items(data):
    for group in ("decisions", "work"):
        for item in data[group]:
            if group == "decisions" and item["status"] != "open":
                continue
            key = digest([group, {k: v for k, v in item.items() if k not in ("checkedAt", "explanation", "batchable")}])
            yield group, item, key


def batch_choice(item):
    if (item.get("batchable") is not True or item.get("weight") != "quick"
            or item.get("replies") or "escalation" in item
            or item.get("holdsDiscoveries") or item.get("hold")
            or any(b.get("phase") not in {"start", "proof"} for b in item.get("blocks", []))):
        return None
    options = item.get("options", [])
    recommended = [i for i, opt in enumerate(options) if opt.get("recommended") is True]
    if len(options) < 2 or len(recommended) != 1:
        return None
    index = recommended[0]
    choice = options[index]
    if (choice.get("reversible") is True and choice.get("label") and choice.get("effect")
            and sum(opt.get("label") == choice["label"] for opt in options) == 1):
        return index
    return None


def board(db):
    result = []
    for name, raw, synced in db.execute("SELECT * FROM programs ORDER BY name DESC"):
        data = json.loads(raw)
        page = dict(name=name, synced=synced, work=[], decisions=[], undelivered=[],
                    title=data["title"], goal=data["goal"], next=data.get("next"),
                    history=data.get("history", []))
        seen = {r[0] for r in db.execute("SELECT key FROM seen WHERE name=?", (name,))}
        replies = {}
        for payload, sent in db.execute("SELECT payload,sent FROM messages WHERE name=? ORDER BY rowid", (name,)):
            msg = json.loads(payload)
            if sent == -1:
                page["undelivered"].append({field: msg[field] for field in ("item", "action", "text")})
            else:
                replies.setdefault(msg["key"], []).append(dict(text=msg["text"], action=msg["action"], sent=bool(sent)))
        active, held = set(data.get("active", [])), set(data.get("held", []))
        for group, item, key in items(data):
            if group == "work" and "active" in data:
                item = dict(item, active=item["id"] in active, held=item["id"] in held)
            entry = dict(item, key=key, seen=key in seen, replies=replies.get(key, []))
            if group == "decisions":
                entry.pop("batchChoice", None)
                index = batch_choice(entry)
                if index is not None:
                    entry["batchChoice"] = index
            page[group].append(entry)
        result.append(page)
    return result


def enqueue(db, name, key, item, action, text):
    identity = digest([name, key, action, text])
    msg = dict(id=identity, key=key, item=item["id"], action=action, text=text)
    db.execute("INSERT INTO messages VALUES(?,?,?,0) ON CONFLICT(id) DO UPDATE SET sent=0 WHERE sent=-1",
               (identity, name, json.dumps(msg)))


def accept_recommendations(db, picks):
    if not isinstance(picks, list) or not picks:
        raise ValueError
    with db:
        db.execute("BEGIN IMMEDIATE")
        eligible = {(p["name"], d["key"]): d for p in board(db)
                    for d in p["decisions"] if "batchChoice" in d}
        for pick in picks:
            if not isinstance(pick, list) or len(pick) != 2 or not all(isinstance(x, str) for x in pick):
                raise ValueError
            name, key = pick
            item = eligible.pop((name, key), None)
            if item is None:
                raise ValueError("Recommendation changed or requires individual review")
            enqueue(db, name, key, item, "answer", item["options"][item["batchChoice"]]["label"])


def submit(db, name, action, keys, text):
    if not isinstance(keys, list) or not keys or not all(isinstance(k, str) for k in keys):
        raise ValueError
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT data FROM programs WHERE name=?", (name,)).fetchone()
        if not row:
            raise ValueError
        data = json.loads(row[0])
        for group, item, key in items(data):
            if key not in keys:
                continue
            if action == "seen" and item.get("state") in ("landed", "done"):
                db.execute("INSERT OR IGNORE INTO seen VALUES(?,?)", (name, key))
                continue
            allowed = ("answer", "question") if group == "decisions" else ("feedback",)
            if len(keys) != 1 or action not in allowed or not isinstance(text, str) or not text.strip():
                raise ValueError
            if action == "answer":
                rows = db.execute("SELECT payload FROM messages WHERE name=? AND sent>=0 ORDER BY rowid DESC", (name,))
                for (payload,) in rows:
                    prior = json.loads(payload)
                    if prior["key"] == key and prior["action"] == "answer":
                        if prior["text"] == text:
                            return
                        raise ValueError("An answer is already saved for this version")
            enqueue(db, name, key, item, action, text)
            return
        if action != "seen":
            raise ValueError


class Handler(BaseHTTPRequestHandler):
    def authorized(self):
        return (self.headers.get("Host") == self.server.destination.host and
                self.headers.get("Tailscale-User-Login") == os.environ["INBOX_LOGIN"])

    def send_media(self, path):
        size = path.stat().st_size
        first, last = 0, size - 1
        partial = self.headers.get("Range")
        if partial:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", partial)
            if not match or not any(match.groups()):
                return self.send_error(416)
            start, end = match.groups()
            first = int(start) if start else max(0, size - int(end))
            if start and end:
                last = min(last, int(end))
            if first > last:
                return self.send_error(416)
        self.send_response(206 if partial else 200)
        self.send_header("Accept-Ranges", "bytes")
        if partial:
            self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
        remaining = last - first + 1
        self.content_headers(mimetypes.guess_type(path.name)[0] or "application/octet-stream", remaining)
        with path.open("rb") as stream:
            stream.seek(first)
            while remaining:
                chunk = stream.read(min(remaining, 256 * 1024))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def content_headers(self, mime, length):
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()

    def respond(self, body, mime="application/json"):
        self.send_response(200)
        self.content_headers(mime, len(body))
        self.wfile.write(body)

    def do_GET(self):
        if not self.authorized():
            return self.send_error(403)
        if self.path == "/board":
            try:
                with closing(database()) as db:
                    result = board(db)
            except sqlite3.OperationalError:
                return self.send_error(503)
            return self.respond(json.dumps(result).encode())
        if self.path in ("/type/Allo-Regular.woff2", "/type/Allo-Bold.woff2", "/type/Allo-OFL.txt"):
            path = Path(__file__).parent / self.path[1:]
            return self.respond(path.read_bytes(), "font/woff2" if path.suffix == ".woff2" else "text/plain")
        asset = "inbox.html" if self.path == "/" else self.path.removeprefix("/")
        if asset in WEB_FILES:
            return self.respond(Path(__file__).with_name(asset).read_bytes(), WEB_FILES[asset])
        if self.path.startswith("/media/") and MEDIA.fullmatch(self.path[7:]):
            path = HOME / self.path[1:]
            if path.is_file():
                return self.send_media(path)
        self.send_error(404)

    def do_POST(self):
        if (not self.authorized() or self.path != "/reply" or self.headers.get("Origin") != self.server.destination.url
                or self.headers.get("Content-Type") != "application/json"):
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 65536:
                raise ValueError
            req = json.loads(self.rfile.read(size))
            with closing(database()) as db:
                if req["action"] == "accept-recommendations":
                    accept_recommendations(db, req["picks"])
                else:
                    submit(db, req["name"], req["action"], req["keys"], req["text"])
        except sqlite3.OperationalError:
            return self.send_error(503)
        except (ValueError, KeyError, TypeError):
            return self.send_error(409)
        self.respond(b"{}")


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["url"]:
        try:
            print(destination().url)
        except (ValueError, OSError) as error:
            sys.exit(str(error))
        sys.exit(0)
    (HOME / "media").mkdir(parents=True, exist_ok=True)
    if sys.argv[1] == "exchange":
        with closing(database()) as db:
            print(json.dumps(exchange(db, **json.load(sys.stdin))))
    elif sys.argv[1] == "serve" and os.environ.get("INBOX_LOGIN"):
        target = Destination(os.environ["INBOX_DNS"])
        with closing(database()) as db:
            schema(db)
        with ThreadingHTTPServer(("127.0.0.1", PORT), Handler) as server:
            server.destination = target
            server.serve_forever()
