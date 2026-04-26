import logging
import time

import httpx

import settings_store

log = logging.getLogger(__name__)

COLORS = {
    "success": 0x2ECC71,
    "failed": 0xF1C40F,
    "error": 0xE74C3C,
}

ICONS = {
    "success": "✅ signup ok",
    "failed": "⚠️ signup rejected",
    "error": "\U0001F6D1 signup error",
}


def _webhook_url() -> str:
    return settings_store.load().get("discord", {}).get("webhook_url", "") or ""


def _post(payload: dict, timeout: float = 5.0) -> tuple[bool, int | None, str | None]:
    url = _webhook_url()
    if not url:
        return False, None, "no webhook configured"
    last_err: str | None = None
    last_status: int | None = None
    for attempt in range(2):
        try:
            with httpx.Client(timeout=timeout) as c:
                r = c.post(url, json=payload)
            last_status = r.status_code
            if r.status_code < 300:
                return True, r.status_code, None
            if r.status_code < 500:
                return False, r.status_code, r.text[:200]
            last_err = f"HTTP {r.status_code}"
        except httpx.HTTPError as e:
            last_err = type(e).__name__ + ": " + str(e)[:200]
        if attempt == 0:
            time.sleep(0.5)
    return False, last_status, last_err


def send(content: str) -> tuple[bool, int | None, str | None]:
    return _post({"content": content})


def _mask_email(email: str) -> str:
    if "@" not in email:
        return "***"
    local, _, domain = email.partition("@")
    head = local[0] if local else "*"
    return f"{head}***@{domain}"


def _proxy_host(proxy_url: str) -> str:
    if not proxy_url:
        return "-"
    try:
        rest = proxy_url.split("://", 1)[-1]
        rest = rest.split("@")[-1]
        return rest.split("/", 1)[0]
    except Exception:
        return "-"


def send_outcome(
    email: str,
    proxy: str,
    status: int | None,
    outcome: str,
    latency_ms: int,
) -> tuple[bool, int | None, str | None]:
    title = ICONS.get(outcome, outcome)
    color = COLORS.get(outcome, 0x95A5A6)
    embed = {
        "title": title,
        "color": color,
        "fields": [
            {"name": "email", "value": _mask_email(email), "inline": True},
            {"name": "proxy", "value": _proxy_host(proxy), "inline": True},
            {"name": "status", "value": str(status) if status is not None else "-", "inline": True},
            {"name": "latency_ms", "value": str(latency_ms), "inline": True},
        ],
    }
    ok, code, err = _post({"embeds": [embed]})
    if not ok:
        log.warning("discord webhook failed: %s (status=%s)", err, code)
    return ok, code, err
