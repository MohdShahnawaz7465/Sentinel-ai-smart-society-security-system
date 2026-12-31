"""Stateless HMAC-SHA256 session tokens for Sentinel AI Companion API."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any, Dict, Optional

_SECRET_KEY = os.environ.get("SENTINEL_API_SECRET", "").encode("utf-8") or os.urandom(32)
TOKEN_TTL_SECONDS = 12 * 3600  # 12 hours


def _b64_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64_decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def create_resident_token(
    resident_id: int,
    society_id: int,
    flat_number: str,
    name: str,
    ttl_seconds: int = TOKEN_TTL_SECONDS,
) -> str:
    """Create a signed token binding resident, society, and flat."""
    payload = {
        "rid": int(resident_id),
        "sid": int(society_id),
        "flat": str(flat_number or ""),
        "name": str(name or ""),
        "scope": "resident",
        "exp": int(time.time()) + int(ttl_seconds),
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    body = _b64_encode(raw)
    sig = hmac.new(_SECRET_KEY, body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64_encode(sig)}"


def verify_resident_token(token: Optional[str]) -> Optional[Dict[str, Any]]:
    """Verify signature and expiration, returning payload dict or None."""
    if not token or not isinstance(token, str) or "." not in token:
        return None
    try:
        body, sig_b64 = token.split(".", 1)
        expected_sig = hmac.new(_SECRET_KEY, body.encode("ascii"), hashlib.sha256).digest()
        actual_sig = _b64_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, actual_sig):
            return None
        payload = json.loads(_b64_decode(body).decode("utf-8"))
        if payload.get("scope") not in (None, "resident"):
            return None
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        if int(payload.get("rid", 0)) <= 0 or int(payload.get("sid", 0)) <= 0:
            return None
        return payload
    except Exception:
        return None


def create_guard_token(
    staff_id: int,
    society_id: int,
    name: str,
    role: str = "Security",
    ttl_seconds: int = TOKEN_TTL_SECONDS,
) -> str:
    """Create a signed token binding security staff, society, and role."""
    payload = {
        "gid": int(staff_id),
        "sid": int(society_id),
        "name": str(name or ""),
        "role": str(role or "Security"),
        "scope": "guard",
        "exp": int(time.time()) + int(ttl_seconds),
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    body = _b64_encode(raw)
    sig = hmac.new(_SECRET_KEY, body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64_encode(sig)}"


def verify_guard_token(token: Optional[str]) -> Optional[Dict[str, Any]]:
    """Verify guard token signature, scope, and expiration."""
    if not token or not isinstance(token, str) or "." not in token:
        return None
    try:
        body, sig_b64 = token.split(".", 1)
        expected_sig = hmac.new(_SECRET_KEY, body.encode("ascii"), hashlib.sha256).digest()
        actual_sig = _b64_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, actual_sig):
            return None
        payload = json.loads(_b64_decode(body).decode("utf-8"))
        if payload.get("scope") != "guard":
            return None
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        if int(payload.get("gid", 0)) <= 0 or int(payload.get("sid", 0)) <= 0:
            return None
        return payload
    except Exception:
        return None
