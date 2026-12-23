from __future__ import annotations

import json
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from . import config, evaluate, guard, llm
from .agent import Agent, Session

WEB = Path(__file__).resolve().parent.parent / "web"
KINDS = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".woff2": "font/woff2"}
STATIC = {"/" + path.relative_to(WEB).as_posix(): path for path in WEB.rglob("*") if path.suffix in KINDS}
STATIC["/"] = WEB / "index.html"
POLICY = ("default-src 'self'; img-src 'self' data: https://static5.lenskart.com https://static1.lenskart.com "
          "https://static.lenskart.com; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")


class App:
    def __init__(self, catalog, data_dir, model):
        self.catalog = catalog
        self.data_dir = Path(data_dir)
        self.model = model
        self.agent = Agent(catalog, model=model, data_dir=data_dir)
        self.sessions = {}
        self.lock = threading.Lock()
        self.last_eval = None
        self.test_count = len(evaluate.generate(catalog, 200))

    def session(self, session_id):
        if session_id not in self.sessions:
            if len(self.sessions) > 200:
                self.sessions.clear()
            session_id = session_id or uuid.uuid4().hex[:12]
            self.sessions[session_id] = Session(session_id)
        return self.sessions[session_id]

    def clear(self, session):
        session.gate_log.clear()
        session.traces.clear()
        session.orders.clear()
        session.turn = 0

    def samples(self):
        with_history = [s for s in dict.fromkeys(self.catalog.history.index) if s in self.catalog.shoppers.index][:4]
        others = [s for s in self.catalog.shoppers.index[:4] if s not in with_history]
        picked = []
        for shopper_id in (with_history + others)[:6]:
            record = self.catalog.shopper(shopper_id)
            label = shopper_id
            if record.get("home_city"):
                label += f", {record['home_city'].title()}"
            if shopper_id in with_history:
                label += ", has order history"
            picked.append({"id": shopper_id, "label": label})
        return picked

    def info(self):
        return {**self.catalog.describe(), "model": self.model.name or "rules only (no key set)",
                "shoppers_sample": self.samples(), "lenses": config.LENSES, "fit_tolerance": config.FIT_TOLERANCE_MM, "tests": self.test_count,
                "assumptions": f"Lens prices, lens making days and delivery days ({config.SAME_CITY_DAYS} in the same city, {config.NEARBY_DAYS} within {config.NEARBY_KM} km, {config.OTHER_CITY_DAYS} further) are our own assumptions.",
                "allowed": guard.ALLOWED, "blocked": guard.BLOCKED, "captured": len(evaluate.read_lines(self.data_dir / "captured.jsonl"))}

    def post(self, path, body):
        session = self.session(str(body.get("session") or ""))
        if path == "/api/chat":
            return {"session": session.id, **self.agent.handle(session, str(body.get("message", "")))}
        if path == "/api/shopper":
            self.clear(session)
            self.agent.load_shopper(session, str(body.get("shopper_id") or "") or None)
            return {"session": session.id, "found": bool(session.shopper_id), **self.agent.state(session)}
        if path == "/api/reset":
            self.clear(session)
            self.agent.load_shopper(session, session.shopper_id)
            return {"session": session.id, **self.agent.state(session)}
        if path == "/api/forget":
            if session.shopper_id:
                self.agent.store.forget(session.shopper_id)
            self.agent.load_shopper(session, session.shopper_id)
            return {"session": session.id, **self.agent.state(session)}
        if path == "/api/tool":
            name = str(body.get("tool", ""))[:40]
            entry = self.agent.gate(session, name, "called directly, skipping the chat; nothing runs without your yes")
            return {"session": session.id, "entry": entry, **self.agent.state(session)}
        if path == "/api/review":
            self.agent.review(session, int(body.get("position", -1)), body.get("approve") is True)
            return {"session": session.id, **self.agent.state(session)}
        if path == "/api/model_output":
            raw = str(body.get("raw", ""))[:2000]
            try:
                parsed = json.loads(raw)
            except ValueError:
                return {"session": session.id, "error": "That is not valid JSON, so the whole reply is thrown away."}
            survived = llm.clean(parsed)
            kept = set(survived["values"]) | {f"{key}_{side}" for side in ("want", "avoid") for key in survived[side]}
            dropped = [key for key in parsed if key not in kept] if isinstance(parsed, dict) else ["whole reply"]
            session.gate_log.append({"time": time.strftime("%H:%M:%S"), "turn": session.turn, "action": "model reply check",
                                     "decision": "FILTERED", "reason": "dropped: " + (", ".join(dropped) or "nothing")})
            return {"session": session.id, "survived": survived, "dropped": dropped, "gate": session.gate_log[-30:]}
        if path == "/api/flag":
            turns = [t["message"] for t in session.traces][-6:]
            if not turns:
                return {"session": session.id, "captured": 0}
            row = {"turns": turns, "shown": [c["sku"] for c in session.cards], "note": str(body.get("note", ""))[:300],
                   "time": time.strftime("%Y-%m-%d %H:%M")}
            self.data_dir.mkdir(parents=True, exist_ok=True)
            with (self.data_dir / "captured.jsonl").open("a") as handle:
                handle.write(json.dumps(row) + "\n")
            return {"session": session.id, "captured": len(evaluate.read_lines(self.data_dir / "captured.jsonl"))}
        if path == "/api/eval":
            self.last_eval = evaluate.run(self.catalog, self.data_dir)
            return self.last_eval
        if path == "/api/traces":
            return {"session": session.id, "traces": session.traces}
        return None


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, status, body, kind):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", POLICY)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, payload, status=200):
            self._send(status, json.dumps(payload, default=str).encode(), "application/json")

        def do_GET(self):
            url = urlparse(self.path)
            if url.path in STATIC:
                path = STATIC[url.path]
                return self._send(200, path.read_bytes(), KINDS[path.suffix])
            if url.path == "/api/info":
                return self._json(app.info())
            self._send(404, b"not found", "text/plain")

        def do_POST(self):
            host = (self.headers.get("Host") or "").split(":")[0]
            if host not in ("127.0.0.1", "localhost"):
                return self._json({"error": "local use only"}, 403)
            if "application/json" not in (self.headers.get("Content-Type") or ""):
                return self._json({"error": "send JSON"}, 415)
            try:
                length = min(int(self.headers.get("Content-Length") or 0), 100000)
                body = json.loads(self.rfile.read(length) or b"{}")
                with app.lock:
                    result = app.post(urlparse(self.path).path, body)
            except Exception as error:
                return self._json({"error": f"{type(error).__name__}: {error}"}, 500)
            if result is None:
                return self._json({"error": "unknown endpoint"}, 404)
            self._json(result)

    return Handler


def serve(catalog, data_dir, model, port):
    app = App(catalog, data_dir, model)
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
    print(f"SahiCart is running. Open http://127.0.0.1:{port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
