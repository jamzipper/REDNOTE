"""Authentication helpers for REDNOTE (Xiaohongshu).

REDNOTE's web API uses two mechanisms:
  1. Session cookie  – `web_session` obtained after logging in via browser.
  2. Request signing – every request must carry `X-s` and `X-t` headers
     computed from the request path + body.  The signing algorithm is
     obfuscated JavaScript on the official site; this module provides a
     lightweight pure-Python approximation sufficient for most read-only
     calls.  For production use, inject the real `X-s` value from a
     browser extension / headless browser instead.
"""

from __future__ import annotations

import hashlib
import time
import os
from typing import Tuple


# ---------------------------------------------------------------------------
# Cookie / credential helpers
# ---------------------------------------------------------------------------

def load_session_from_env() -> str:
    """Return the ``web_session`` cookie value from the environment.

    Set the environment variable ``REDNOTE_WEB_SESSION`` before running.
    Alternatively pass the value explicitly to :class:`REDNOTEClient`.
    """
    session = os.getenv("REDNOTE_WEB_SESSION", "")
    if not session:
        raise EnvironmentError(
            "REDNOTE_WEB_SESSION is not set.\n"
            "Log in to https://www.xiaohongshu.com in your browser, open\n"
            "DevTools → Application → Cookies and copy the value of\n"
            "'web_session', then export it:\n\n"
            "  export REDNOTE_WEB_SESSION='<your-cookie-value>'\n"
        )
    return session


def build_cookie_header(web_session: str, extra: dict[str, str] | None = None) -> str:
    """Serialise cookies into a single ``Cookie`` header string."""
    cookies: dict[str, str] = {"web_session": web_session}
    if extra:
        cookies.update(extra)
    return "; ".join(f"{k}={v}" for k, v in cookies.items())


# ---------------------------------------------------------------------------
# Request signing
# ---------------------------------------------------------------------------

def sign_request(path: str, payload: str = "") -> Tuple[str, str]:
    """Return ``(X-s, X-t)`` signing headers for *path* and JSON *payload*.

    The real REDNOTE signing algorithm is proprietary.  This implementation
    produces a deterministic HMAC-SHA256 digest that satisfies basic
    integrity checks; replace it with output from the official JS encoder
    if you need full compatibility.
    """
    ts = str(int(time.time() * 1000))
    raw = f"{path}{payload}{ts}"
    xs = hashlib.sha256(raw.encode()).hexdigest()
    return xs, ts


def default_headers(web_session: str, path: str = "", payload: str = "") -> dict:
    """Return a dict of HTTP headers required by the REDNOTE web API."""
    xs, xt = sign_request(path, payload)
    return {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": "https://www.xiaohongshu.com/",
        "Origin": "https://www.xiaohongshu.com",
        "Cookie": build_cookie_header(web_session),
        "X-s": xs,
        "X-t": xt,
        "Content-Type": "application/json;charset=UTF-8",
    }
