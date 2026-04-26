import logging
import secrets
import threading
import time
import uuid
from copy import deepcopy
from typing import Any, Callable

import anyio
import httpx

import discord as discord_webhook
from proxy_pool import ProxyPool

log = logging.getLogger(__name__)

MAX_EMAILS_PER_RUN = 100
MAX_CONCURRENCY = 2
PER_PROXY_RPS = 1.0
REQUEST_TIMEOUT = 10.0
BODY_TRUNCATE_BYTES = 4096
DEFAULT_HEADERS = {"X-Signup-Tester": "1"}


def _classify(status: int | None, exc: Exception | None) -> str:
    if exc is not None:
        return "error"
    if status is None:
        return "error"
    if 200 <= status < 300:
        return "success"
    if 400 <= status < 500:
        return "failed"
    return "error"


def _render_body(template: Any, email: str, password: str) -> Any:
    if isinstance(template, str):
        return template.replace("{{email}}", email).replace("{{password}}", password)
    if isinstance(template, list):
        return [_render_body(v, email, password) for v in template]
    if isinstance(template, dict):
        return {k: _render_body(v, email, password) for k, v in template.items()}
    return template


class Runner:
    def __init__(self, target: dict, event_publish: Callable[[dict], None]):
        self._target = target
        self._publish = event_publish
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._counts = {
            "queued": 0,
            "in_flight": 0,
            "success": 0,
            "failed": 0,
            "error": 0,
            "cancelled": 0,
            "dropped": 0,
        }
        self._run_id: str | None = None

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def status(self) -> dict:
        with self._lock:
            return {
                "run_id": self._run_id,
                "running": self._thread is not None and self._thread.is_alive(),
                **self._counts,
            }

    def start(self, emails: list[str], proxies: list[str]) -> dict:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return {"ok": False, "error": "a run is already in progress"}
            if not emails:
                return {"ok": False, "error": "no emails provided"}
            if not proxies:
                return {"ok": False, "error": "no proxies provided"}

            dropped = max(0, len(emails) - MAX_EMAILS_PER_RUN)
            emails = emails[:MAX_EMAILS_PER_RUN]
            self._stop_event = threading.Event()
            self._run_id = uuid.uuid4().hex[:12]
            self._counts = {
                "queued": len(emails),
                "in_flight": 0,
                "success": 0,
                "failed": 0,
                "error": 0,
                "cancelled": 0,
                "dropped": dropped,
            }

            def target():
                try:
                    anyio.run(self._main, emails, proxies)
                except Exception as e:
                    log.exception("runner crashed")
                    self._publish(
                        {"type": "fatal", "run_id": self._run_id, "error": repr(e)}
                    )

            self._thread = threading.Thread(
                target=target, name="signup-runner", daemon=True
            )
            self._thread.start()
            self._publish(
                {
                    "type": "start",
                    "run_id": self._run_id,
                    "total": len(emails),
                    "dropped": dropped,
                }
            )
            return {"ok": True, "run_id": self._run_id, "dropped": dropped}

    def stop(self) -> dict:
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                return {"ok": False, "error": "no run in progress"}
            self._stop_event.set()
            return {"ok": True}

    def _bump(self, key: str, delta: int = 1) -> None:
        with self._lock:
            self._counts[key] = self._counts.get(key, 0) + delta

    async def _main(self, emails: list[str], proxies: list[str]):
        pool = ProxyPool(proxies)
        sem = anyio.Semaphore(MAX_CONCURRENCY)
        proxy_locks: dict[str, anyio.Lock] = {p: anyio.Lock() for p in proxies}
        proxy_last: dict[str, float] = {p: 0.0 for p in proxies}

        try:
            async with anyio.create_task_group() as tg:
                for email in emails:
                    if self._stop_event.is_set():
                        break
                    tg.start_soon(
                        self._run_one, email, pool, sem, proxy_locks, proxy_last
                    )
        finally:
            self._publish(
                {"type": "done", "run_id": self._run_id, "counts": self.status()}
            )

    async def _run_one(
        self,
        email: str,
        pool: ProxyPool,
        sem: anyio.Semaphore,
        proxy_locks: dict[str, anyio.Lock],
        proxy_last: dict[str, float],
    ):
        async with sem:
            if self._stop_event.is_set():
                self._bump("queued", -1)
                self._bump("cancelled")
                self._publish(
                    {
                        "type": "result",
                        "run_id": self._run_id,
                        "email": email,
                        "outcome": "cancelled",
                        "proxy": "",
                        "status": None,
                        "latency_ms": 0,
                        "body": "",
                    }
                )
                return

            proxy = pool.next()
            if proxy is None:
                self._bump("queued", -1)
                self._bump("error")
                self._publish(
                    {
                        "type": "result",
                        "run_id": self._run_id,
                        "email": email,
                        "outcome": "error",
                        "proxy": "",
                        "status": None,
                        "latency_ms": 0,
                        "body": "all proxies in cooldown",
                    }
                )
                return

            # per-proxy throttle: 1 rps
            async with proxy_locks[proxy]:
                wait = (1.0 / PER_PROXY_RPS) - (time.monotonic() - proxy_last[proxy])
                if wait > 0:
                    await anyio.sleep(wait)
                proxy_last[proxy] = time.monotonic()

            self._bump("queued", -1)
            self._bump("in_flight")

            password = secrets.token_urlsafe(16)
            method = self._target.get("TARGET_METHOD", "POST").upper()
            url = self._target["TARGET_URL"]
            headers = {**DEFAULT_HEADERS, **self._target.get("TARGET_HEADERS", {})}
            body = _render_body(deepcopy(self._target.get("TARGET_BODY_TEMPLATE", {})), email, password)

            t0 = time.monotonic()
            status: int | None = None
            exc: Exception | None = None
            body_text = ""
            try:
                async with httpx.AsyncClient(
                    timeout=REQUEST_TIMEOUT, proxy=proxy, headers=headers
                ) as client:
                    if isinstance(body, (dict, list)):
                        r = await client.request(method, url, json=body)
                    else:
                        r = await client.request(method, url, content=body)
                status = r.status_code
                body_text = r.text[:BODY_TRUNCATE_BYTES]
            except Exception as e:
                exc = e
                body_text = f"{type(e).__name__}: {str(e)[:BODY_TRUNCATE_BYTES]}"
            latency_ms = int((time.monotonic() - t0) * 1000)
            outcome = _classify(status, exc)

            if outcome == "error":
                pool.report_error(proxy)
            else:
                pool.report_ok(proxy)

            self._bump("in_flight", -1)
            self._bump(outcome)

            self._publish(
                {
                    "type": "result",
                    "run_id": self._run_id,
                    "email": email,
                    "outcome": outcome,
                    "proxy": proxy,
                    "status": status,
                    "latency_ms": latency_ms,
                    "body": body_text,
                }
            )

            try:
                await anyio.to_thread.run_sync(
                    discord_webhook.send_outcome, email, proxy, status, outcome, latency_ms
                )
            except Exception:
                log.exception("discord notify failed")
