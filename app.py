import json
import logging
import os
import queue
import socket
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_from_directory

import discord as discord_webhook
import proxy_pool
import settings_store
from runner import Runner

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")

ROOT = Path(__file__).parent
STATIC = ROOT / "static"
CONFIG_PATH = ROOT / "config.json"


def _load_target_config() -> dict:
    cfg: dict = {}
    if CONFIG_PATH.exists():
        try:
            cfg = json.loads(CONFIG_PATH.read_text())
        except json.JSONDecodeError as e:
            sys.exit(f"config.json is malformed: {e}")
    if os.environ.get("TARGET_URL"):
        cfg["TARGET_URL"] = os.environ["TARGET_URL"]
    if os.environ.get("TARGET_METHOD"):
        cfg["TARGET_METHOD"] = os.environ["TARGET_METHOD"]
    if os.environ.get("TARGET_HEADERS_JSON"):
        cfg["TARGET_HEADERS"] = json.loads(os.environ["TARGET_HEADERS_JSON"])
    if os.environ.get("TARGET_BODY_TEMPLATE_JSON"):
        cfg["TARGET_BODY_TEMPLATE"] = json.loads(os.environ["TARGET_BODY_TEMPLATE_JSON"])

    if not cfg.get("TARGET_URL"):
        sys.exit(
            "Missing TARGET_URL — copy config.example.json to config.json and set the "
            "signup endpoint you have written authorization to test."
        )
    cfg.setdefault("TARGET_METHOD", "POST")
    cfg.setdefault("TARGET_HEADERS", {})
    cfg.setdefault("TARGET_BODY_TEMPLATE", {"email": "{{email}}", "password": "{{password}}"})
    return cfg


class EventBus:
    """Thread-safe fan-out for SSE events."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subs: list[queue.Queue] = []

    def publish(self, evt: dict) -> None:
        evt = {**evt, "ts": datetime.now(timezone.utc).isoformat()}
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait(evt)
            except queue.Full:
                pass

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=1024)
        with self._lock:
            self._subs.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            try:
                self._subs.remove(q)
            except ValueError:
                pass


TARGET = _load_target_config()
BUS = EventBus()
RUNNER = Runner(TARGET, BUS.publish)

app = Flask(__name__, static_folder=None)


@app.route("/")
def index():
    return send_from_directory(STATIC, "index.html")


@app.route("/static/<path:path>")
def static_files(path):
    return send_from_directory(STATIC, path)


@app.get("/api/config")
def api_config():
    cfg = settings_store.load()
    consent = cfg.get("consent", {})
    return jsonify(
        {
            "target_url": TARGET["TARGET_URL"],
            "target_method": TARGET["TARGET_METHOD"],
            "consent": consent,
            "limits": {
                "max_concurrent": 2,
                "per_proxy_rps": 1,
                "max_emails_per_run": 100,
            },
        }
    )


@app.get("/api/settings/discord")
def api_discord_get():
    cfg = settings_store.load()
    url = cfg.get("discord", {}).get("webhook_url", "")
    return jsonify({"webhook_url": "***" if url else ""})


@app.put("/api/settings/discord")
def api_discord_put():
    body = request.get_json(silent=True) or {}
    new_url = body.get("webhook_url", "")
    if new_url == "***":
        return jsonify({"ok": True, "unchanged": True})
    if new_url and not new_url.startswith("https://"):
        return jsonify({"ok": False, "error": "webhook_url must be https"}), 400
    settings_store.update("discord", {"webhook_url": new_url})
    return jsonify({"ok": True})


@app.post("/api/settings/discord/test")
def api_discord_test():
    ok, status, err = discord_webhook.send("✅ Signup tester webhook check")
    return jsonify({"ok": ok, "status": status, "error": err})


@app.put("/api/settings/consent")
def api_consent_put():
    body = request.get_json(silent=True) or {}
    accepted = bool(body.get("accepted"))
    reference = (body.get("reference") or "").strip()
    patch = {
        "accepted": accepted,
        "reference": reference,
        "accepted_at": datetime.now(timezone.utc).isoformat() if accepted else None,
    }
    section = settings_store.update("consent", patch)
    return jsonify(section)


@app.post("/api/proxies/parse")
def api_proxies_parse():
    body = request.get_json(silent=True) or {}
    raw = body.get("text", "") or ""
    valid: list[str] = []
    invalid: list[dict] = []
    seen: set[str] = set()
    for i, line in enumerate(raw.splitlines(), 1):
        s = line.strip()
        if not s:
            continue
        try:
            normalized = proxy_pool.parse_line(s)
            if normalized in seen:
                continue
            seen.add(normalized)
            valid.append(normalized)
        except proxy_pool.ParseError as e:
            invalid.append({"line": i, "raw": s[:120], "error": str(e)})
    return jsonify({"valid": valid, "invalid": invalid})


@app.post("/api/run/start")
def api_run_start():
    body = request.get_json(silent=True) or {}
    cfg = settings_store.load()
    if not cfg.get("consent", {}).get("accepted"):
        return jsonify({"ok": False, "error": "authorization consent required"}), 403
    emails = body.get("emails") or []
    proxies = body.get("proxies") or []
    if not isinstance(emails, list) or not isinstance(proxies, list):
        return jsonify({"ok": False, "error": "emails and proxies must be lists"}), 400
    result = RUNNER.start(emails, proxies)
    if not result.get("ok"):
        return jsonify(result), 409 if "in progress" in (result.get("error") or "") else 400
    return jsonify(result)


@app.post("/api/run/stop")
def api_run_stop():
    return jsonify(RUNNER.stop())


@app.get("/api/run/status")
def api_run_status():
    return jsonify(RUNNER.status())


@app.get("/api/run/events")
def api_run_events():
    def stream():
        q = BUS.subscribe()
        try:
            yield ":hello\n\n"
            last_ping = time.monotonic()
            while True:
                try:
                    evt = q.get(timeout=15)
                    yield f"data: {json.dumps(evt)}\n\n"
                except queue.Empty:
                    if time.monotonic() - last_ping > 14:
                        yield ":ping\n\n"
                        last_ping = time.monotonic()
        finally:
            BUS.unsubscribe(q)

    return Response(stream(), mimetype="text/event-stream")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _serve(port: int) -> None:
    from werkzeug.serving import make_server

    server = make_server("127.0.0.1", port, app, threaded=True)
    log.info("serving on http://127.0.0.1:%d", port)
    server.serve_forever()


def main() -> None:
    port = int(os.environ.get("PORT") or _free_port())
    threading.Thread(target=_serve, args=(port,), daemon=True).start()
    url = f"http://127.0.0.1:{port}/"
    log.info("target endpoint: %s %s", TARGET["TARGET_METHOD"], TARGET["TARGET_URL"])

    if os.environ.get("HEADLESS") == "1":
        log.info("HEADLESS=1; not launching webview. Open %s in a browser.", url)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return

    try:
        import webview
    except ImportError:
        log.warning("pywebview not installed; falling back to browser. Open %s", url)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return

    webview.create_window("Signup Tester", url, width=1100, height=780)
    webview.start()


if __name__ == "__main__":
    main()
