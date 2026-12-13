"""The receiving end for the Chrome extension.

The extension opens the shops' category pages in your own Chrome, once a day, and sends each page here.
The server decides what to read (from sources.json), parses every page, saves the prices and tells the
extension which page to open next. When the extension is done, the website data is rebuilt.

  POST /api/collector/start   {}                                   -> {run_id, jobs:[{id, shop, category, url}]}
  POST /api/collector/page    {run_id, job_id, url, status, html_gz} -> {found, new, next}
  POST /api/collector/finish  {run_id, log}                         -> summary
  GET  /api/collector/ping                                          -> {ok, version}
All need the header  Authorization: Bearer <INGEST_TOKEN>.
"""
import base64
import gzip
import hmac
import json
import logging
import os
import secrets
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

from . import db
from .build import build
from .shops import page_url, parse_page

log = logging.getLogger("techdeal.collector")
MAX_BODY = 12 * 1024 * 1024
DB_LOCK = threading.Lock()


class Collector:
    def __init__(self, db_path: str, public_dir: str, load_sources, token: str, tz: ZoneInfo):
        self.db_path, self.public_dir, self.load_sources = db_path, public_dir, load_sources
        self.token, self.tz = token, tz
        self.runs: dict[str, dict] = {}

    # --- actions ---------------------------------------------------------------------------------
    def start(self, _body: dict) -> dict:
        sources = self.load_sources()
        run_id = secrets.token_hex(8)
        jobs = []
        for cat_id, cat in sources["categories"].items():
            for shop_id, urls in cat["sources"].items():
                cfg = sources["shops"].get(shop_id)
                if not cfg or cfg.get("mode", "browser") != "browser" or not cfg.get("enabled", True):
                    continue
                for url in urls:
                    jobs.append({"id": len(jobs), "shop": shop_id, "category": cat_id, "url": page_url(cfg, url, 1),
                                 "base": url, "page": 1, "seen": set(), "found": 0})
        run = {"id": run_id, "day": datetime.now(self.tz).date().isoformat(),
               "started": datetime.now(self.tz).isoformat(timespec="minutes"),
               "sources": sources, "jobs": jobs, "saved_urls": set(), "blocked": set(), "pages": 0}
        self.runs = {k: v for k, v in self.runs.items() if v["day"] == run["day"]}  # forget older runs
        self.runs[run_id] = run
        log.info("Collection %s started: %d category pages to read", run_id, len(jobs))
        return {"run_id": run_id, "day": run["day"],
                "jobs": [{k: j[k] for k in ("id", "shop", "category", "url")} for j in jobs]}

    def page(self, body: dict) -> dict:
        run = self._run(body)
        job = run["jobs"][int(body["job_id"])]
        cfg = run["sources"]["shops"][job["shop"]]
        status = body.get("status", "ok")
        run["pages"] += 1
        if status != "ok" or not body.get("html_gz"):
            if status == "blocked":
                run["blocked"].add(job["shop"])
            log.warning("%s %s: page %s came back '%s'", job["shop"], job["category"], body.get("url"), status)
            return {"found": 0, "new": 0, "next": None}
        html = gzip.decompress(base64.b64decode(body["html_gz"])).decode("utf-8", "replace")
        url = body.get("url") or page_url(cfg, job["base"], job["page"])
        offers = parse_page(job["shop"], cfg, html, url)
        new = [o for o in offers if o.url not in job["seen"]]
        job["seen"].update(o.url for o in new)
        job["found"] += len(new)
        # a product listed in two categories is saved once, in the first one
        to_save = [o for o in new if o.url not in run["saved_urls"]]
        run["saved_urls"].update(o.url for o in to_save)
        with DB_LOCK:
            con = db.connect(self.db_path)
            try:
                db.save_offers(con, job["category"], to_save, run["day"])
            finally:
                con.close()
        log.info("%s %s page %d: %d products, %d new", job["shop"], job["category"], job["page"], len(offers), len(new))
        nxt = None
        if new and job["page"] < cfg.get("max_pages", 30):
            job["page"] += 1
            nxt = page_url(cfg, job["base"], job["page"])
        return {"found": len(offers), "new": len(new), "next": nxt}

    def finish(self, body: dict) -> dict:
        run = self._run(body)
        with DB_LOCK:
            con = db.connect(self.db_path)
            try:
                summary = build(con, self.public_dir, run["sources"], run["day"])
                shops = {}
                for j in run["jobs"]:
                    s = shops.setdefault(j["shop"], {"products": 0, "errors": []})
                    s["products"] += j["found"]
                for s in run["blocked"]:
                    shops.setdefault(s, {"products": 0, "errors": []})["errors"].append(
                        "Stopped: the shop showed a 'verify you are human' check")
                status = {"started": run["started"], "finished": datetime.now(self.tz).isoformat(timespec="minutes"),
                          "via": "chrome extension", "pages": run["pages"], "shops": shops, "categories": summary,
                          "extension_log": (body.get("log") or [])[-200:]}
                con.execute("INSERT INTO runs(started, finished, summary) VALUES(?,?,?)",
                            (status["started"], status["finished"], json.dumps(status)))
                con.commit()
            finally:
                con.close()
        os.makedirs(self.public_dir, exist_ok=True)
        with open(os.path.join(self.public_dir, "status.json"), "w") as fh:
            json.dump(status, fh, indent=1)
        log.info("Collection %s finished: %s", run["id"], json.dumps({k: v["products"] for k, v in shops.items()}))
        self.runs.pop(run["id"], None)
        return {"categories": summary, "shops": shops}

    def _run(self, body: dict) -> dict:
        run = self.runs.get(str(body.get("run_id")))
        if not run:
            raise LookupError("unknown run (the server was restarted?): start again")
        return run

    # --- HTTP ------------------------------------------------------------------------------------
    def handler(self):
        collector = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "techdeal"

            def log_message(self, fmt, *args):  # quiet; actions are logged above
                pass

            def _reply(self, code: int, data: dict):
                raw = json.dumps(data).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _authorized(self) -> bool:
                if not collector.token:
                    self._reply(503, {"error": "INGEST_TOKEN is not set in .env on the server"})
                    return False
                given = (self.headers.get("Authorization") or "").removeprefix("Bearer ").strip()
                if not hmac.compare_digest(given.encode(), collector.token.encode()):
                    self._reply(401, {"error": "wrong key"})
                    return False
                return True

            def do_GET(self):
                if self.path.rstrip("/") == "/api/collector/ping" and self._authorized():
                    self._reply(200, {"ok": True, "version": os.environ.get("GIT_COMMIT", "dev")})
                elif self.path.rstrip("/") != "/api/collector/ping":
                    self._reply(404, {"error": "not found"})

            def do_POST(self):
                action = self.path.rstrip("/").rsplit("/", 1)[-1]
                fn = {"start": collector.start, "page": collector.page, "finish": collector.finish}.get(action)
                if not self.path.startswith("/api/collector/") or not fn:
                    return self._reply(404, {"error": "not found"})
                if not self._authorized():
                    return
                n = int(self.headers.get("Content-Length") or 0)
                if n > MAX_BODY:
                    return self._reply(413, {"error": "too large"})
                try:
                    body = json.loads(self.rfile.read(n) or b"{}")
                    self._reply(200, fn(body))
                except LookupError as e:
                    self._reply(409, {"error": str(e)})
                except Exception as e:
                    log.exception("collector %s failed", action)
                    self._reply(500, {"error": str(e)[:300]})

        return Handler

    def serve(self, port: int = 8080):
        srv = ThreadingHTTPServer(("0.0.0.0", port), self.handler())
        t = threading.Thread(target=srv.serve_forever, daemon=True, name="collector")
        t.start()
        log.info("Collector listening on port %d (for the Chrome extension)", port)
        return srv
