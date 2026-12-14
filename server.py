"""Run with python3 server.py, then visit /match/ or / for free mixing."""
import argparse
import json
import re
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


SITE = Path(__file__).resolve().parent
PAGES = {
    "/": "index.html",
    "/index.html": "index.html",
    "/match": "match/index.html",
    "/match/": "match/index.html",
    "/match/index.html": "match/index.html",
}
SEASONS = "ls bs ws lsu csu ssu sau wau dau dwi cwi bwi".split()
FAMILIES = ["spring", "summer", "autumn", "winter"]
COLOR = re.compile(r"#[0-9a-f]{6}")
TABS = {"name": "color_name", "fam": "family", "s12": "season"}
CONFIG = {"public": True, "mpublic": True, "admin": False}
RANKS = """
    WITH ranked AS (
        SELECT device, name, n, 1.0 * total / n AS avg,
               row_number() OVER (ORDER BY 1.0 * total / n DESC, rowid) AS rank
        FROM players WHERE n >= 3
    )
"""
SCHEMA = """
    CREATE TABLE IF NOT EXISTS players (
        device TEXT PRIMARY KEY, name TEXT NOT NULL,
        n INTEGER NOT NULL, total INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS votes (
        device TEXT NOT NULL, hex TEXT NOT NULL, color_name TEXT NOT NULL,
        family TEXT, season TEXT, PRIMARY KEY (device, hex)
    );
    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        message TEXT NOT NULL, name TEXT, reply TEXT, page TEXT, lang TEXT
    );
"""


def field(data, key, maximum, minimum=0):
    value = data.get(key, "")
    if not isinstance(value, str) or not minimum <= len(value.strip()) <= maximum:
        raise ValueError("Invalid " + key)
    return value.strip()


def player_id(data):
    device = field(data, "d", 64)
    if not re.fullmatch(r"[A-Za-z0-9-]{8,64}", device):
        raise ValueError("Invalid player")
    return device


def leaderboard(db, device):
    def entry(row):
        return dict(name=row["name"], avg=row["avg"], rank=row["rank"],
                    n=row["n"], me=row["device"] == device)
    rows = db.execute(RANKS + "SELECT * FROM ranked ORDER BY rank LIMIT 100")
    me = db.execute(RANKS + "SELECT * FROM ranked WHERE device = ?", (device,)).fetchone()
    return {"items": [entry(r) for r in rows], "me": entry(me) if me else None}


def record_score(db, data):
    device = player_id(data)
    name = field(data, "name", 10, 1)
    pct = data.get("pct")
    if type(pct) is not int or not 0 <= pct <= 100:
        raise ValueError("Invalid score")
    db.execute("""
        INSERT INTO players (device, name, n, total) VALUES (?, ?, 1, ?)
        ON CONFLICT(device) DO UPDATE SET
            name = excluded.name, n = n + 1, total = total + excluded.total
    """, (device, name, pct))
    row = db.execute("SELECT n, total FROM players WHERE device = ?", (device,)).fetchone()
    rank = db.execute(RANKS + "SELECT rank FROM ranked WHERE device = ?", (device,)).fetchone()
    return {"n": row["n"], "avg": row["total"] / row["n"],
            "rank": rank[0] if rank else None, "public": CONFIG["mpublic"]}


def save_votes(db, data):
    device = player_id(data)
    added, removed, groups = data.get("add"), data.get("del"), data.get("groups", {})
    if not isinstance(added, list) or not isinstance(removed, list) or not isinstance(groups, dict):
        raise ValueError("Invalid vote batch")
    if len(added) + len(removed) > 50:
        raise ValueError("Too many colors")
    for color in added + removed:
        if not isinstance(color, str) or not COLOR.fullmatch(color):
            raise ValueError("Invalid color")
    for color in added:
        group = groups.get(color, {})
        if not isinstance(group, dict):
            raise ValueError("Invalid color group")
        name = group.get("name", color)
        season = group.get("s12")
        if not isinstance(name, str) or not COLOR.fullmatch(name) or (season is not None and season not in SEASONS):
            raise ValueError("Invalid color group")
        family = FAMILIES[SEASONS.index(season) // 3] if season else None
        db.execute("INSERT OR IGNORE INTO votes VALUES (?, ?, ?, ?, ?)",
                   (device, color, name, family, season))
    db.executemany("DELETE FROM votes WHERE device = ? AND hex = ?", ((device, color) for color in removed))
    return {"ok": True}


def color_ranking(db, path, query):
    tab = query.get("tab", ["name"])[0]
    if tab not in TABS:
        raise ValueError("Unknown tab")
    column = TABS[tab]
    if path == "/api/rank/detail":
        rows = db.execute(f"""
            SELECT hex, count(*) AS n FROM votes WHERE {column} = ?
            GROUP BY hex ORDER BY n DESC, hex
        """, (query.get("key", [""])[0],))
    else:
        rows = db.execute(f"""
            SELECT {column} AS k, count(*) AS n FROM votes WHERE {column} IS NOT NULL
            GROUP BY {column} ORDER BY n DESC, k
        """)
    return {"items": [dict(row) for row in rows]}


class Handler(BaseHTTPRequestHandler):
    def respond(self, status, body, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, status, payload):
        self.respond(status, json.dumps(payload).encode(), "application/json; charset=utf-8")

    def route(self):
        url = urlsplit(self.path)
        path, query = url.path, parse_qs(url.query)
        if self.command != "POST" and path in PAGES:
            page = (SITE / "docs" / PAGES[path]).read_bytes()
            page = page.replace(b'<html lang="ja">', b'<html lang="ja" data-server>', 1)
            self.respond(200, page, "text/html; charset=utf-8")
            return
        if self.command != "POST" and path == "/api/rank/config":
            self.json(200, CONFIG)
            return
        with closing(sqlite3.connect(self.server.database, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            if self.command == "POST":
                if self.headers.get("Sec-Fetch-Site") == "cross-site":
                    self.json(403, {"error": "Cross-site submission"})
                    return
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 65536:
                    raise ValueError("Invalid request length")
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise ValueError("Expected an object")
                if path == "/api/rank/score":
                    result = record_score(db, data)
                elif path == "/api/rank/name":
                    db.execute("UPDATE players SET name = ? WHERE device = ?",
                               (field(data, "name", 10, 1), player_id(data)))
                    result = {"ok": True}
                elif path == "/api/rank/vote":
                    result = save_votes(db, data)
                elif path == "/api/contact":
                    if not data.get("website"):
                        db.execute("""
                            INSERT INTO messages (message, name, reply, page, lang)
                            VALUES (?, ?, ?, ?, ?)
                        """, (field(data, "message", 4000, 2), field(data, "name", 80),
                              field(data, "reply", 200), field(data, "page", 256), field(data, "lang", 20)))
                    result = {"ok": True}
                else:
                    self.json(404, {"error": "Unknown path"})
                    return
            elif path == "/api/rank/mrank":
                result = leaderboard(db, query.get("d", [""])[0])
            elif path in ("/api/rank/ranking", "/api/rank/detail"):
                result = color_ranking(db, path, query)
            else:
                self.json(404, {"error": "Unknown path"})
                return
        self.json(200, result)

    def handle_request(self):
        try:
            self.route()
        except (ValueError, UnicodeError):
            self.json(400, {"error": "Invalid request"})
        except sqlite3.Error:
            self.log_error("Database error")
            self.json(503, {"error": "Database unavailable"})
        except FileNotFoundError:
            self.json(404, {"error": "File unavailable"})

    do_GET = do_HEAD = do_POST = handle_request


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=3000)
    parser.add_argument("--database", type=Path, default=SITE / "colormixing.sqlite3")
    args = parser.parse_args()
    with closing(sqlite3.connect(args.database)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
    with ThreadingHTTPServer((args.host, args.port), Handler) as server:
        server.database = args.database
        server.serve_forever()
