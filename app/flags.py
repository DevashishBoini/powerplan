"""Flagsmith integration with a local fallback.

Vendor-level flags (identity = vendor id, trait vendor_type) drive business rules.
Customer-level flags (identity = cust-<name>) drive the A/B tone and % rollout.
If FLAGSMITH_ENV_KEY is unset or Flagsmith is unreachable we fall back to
DEFAULTS, which can also be changed at runtime via /api/dev/flags (dev only).
"""
from __future__ import annotations

import logging
import os
import time

log = logging.getLogger("powerplan.flags")

DEFAULTS = {
    "daily_capacity": 20,
    "order_cutoff_time": "18:00",
    "waitlist_mode": False,
    "delay_message_tone": "apologetic",
    "voice_replies": True,
    "kannada_support": True,
}
CATERER_CAPACITY = 100  # mirrors the `caterers` segment override in Flagsmith

_overrides: dict = {}  # local dev overrides (used when Flagsmith isn't configured)
_cache: dict = {}
CACHE_TTL = 2.0
_fs = None
_fs_failed_at = 0.0


def _client():
    global _fs
    key = os.getenv("FLAGSMITH_ENV_KEY")
    if not key:
        return None
    if _fs is None:
        from flagsmith import Flagsmith

        _fs = Flagsmith(environment_key=key, request_timeout_seconds=2)
    return _fs


def enabled() -> bool:
    return bool(os.getenv("FLAGSMITH_ENV_KEY"))


def set_override(name: str, value) -> None:
    _overrides[name] = value
    _cache.clear()


def _identity_flags(identifier: str, traits: dict | None = None):
    """Return a Flagsmith Flags object, cached ~2s, or None on failure."""
    global _fs_failed_at
    now = time.time()
    hit = _cache.get(identifier)
    if hit and now - hit[0] < CACHE_TTL:
        return hit[1]
    fs = _client()
    if fs is None or now - _fs_failed_at < 5:  # back off after a failure
        return None
    try:
        flags = fs.get_identity_flags(identifier=identifier, traits=traits or {})
        _cache[identifier] = (now, flags)
        return flags
    except Exception as exc:  # network down, bad key...
        log.warning("Flagsmith unavailable, using defaults: %s", exc)
        _fs_failed_at = now
        return None


def _value(flags, name):
    if name in _overrides:
        return _overrides[name]
    if flags is not None:
        try:
            v = flags.get_feature_value(name)
            if v is not None and v != "":
                return v
        except Exception:
            pass
    return DEFAULTS[name]


def _enabled(flags, name) -> bool:
    if name in _overrides:
        return bool(_overrides[name])
    if flags is not None:
        try:
            return bool(flags.is_feature_enabled(name))
        except Exception:
            pass
    return DEFAULTS[name]


def vendor_flags(vendor_id: str, vendor_type: str = "home_baker") -> dict:
    f = _identity_flags(vendor_id, {"vendor_type": vendor_type})
    if f is None and "daily_capacity" not in _overrides and vendor_type == "caterer":
        capacity = CATERER_CAPACITY
    else:
        try:
            capacity = int(float(_value(f, "daily_capacity")))
        except (TypeError, ValueError):
            capacity = DEFAULTS["daily_capacity"]
    return {
        "daily_capacity": capacity,
        "order_cutoff_time": str(_value(f, "order_cutoff_time")),
        "waitlist_mode": _enabled(f, "waitlist_mode"),
        "kannada_support": _enabled(f, "kannada_support"),
        "source": "flagsmith" if f is not None else ("override" if _overrides else "defaults"),
    }


def customer_flags(customer: str) -> dict:
    f = _identity_flags(f"cust-{(customer or 'anon').lower()}")
    tone = str(_value(f, "delay_message_tone"))
    if tone not in ("apologetic", "discount_offer"):
        tone = "apologetic"
    return {"tone": tone, "voice_replies": _enabled(f, "voice_replies")}
