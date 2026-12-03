"""Environment-based runtime settings for API / deploy."""

from __future__ import annotations

import os
from pathlib import Path

from simulation.recorder import DEFAULT_RUNS_DIR

DEFAULT_DEV_ORIGINS = [
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://127.0.0.1:4173",
    "http://localhost:4173",
    "http://127.0.0.1:3000",
    "http://localhost:3000",
]


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def runs_dir() -> Path:
    return Path(os.environ.get("ASE_RUNS_DIR", str(DEFAULT_RUNS_DIR)))


def cors_origins() -> list[str]:
    """Comma-separated ASE_CORS_ORIGINS. Production should set this explicitly."""
    raw = os.environ.get("ASE_CORS_ORIGINS", "").strip()
    if raw:
        return [o.strip() for o in raw.split(",") if o.strip()]
    if env_bool("ASE_PRODUCTION", False):
        # Fail closed: no wildcard. Empty list blocks browser CORS until configured.
        return []
    return list(DEFAULT_DEV_ORIGINS)


def cors_origin_regex() -> str | None:
    """Optional ASE_CORS_ORIGIN_REGEX for Vercel preview URLs, etc.

    Starlette matches this in addition to the explicit allowlist. Empty / unset
    disables regex matching.
    """
    raw = os.environ.get("ASE_CORS_ORIGIN_REGEX", "").strip()
    return raw or None


def max_websocket_connections() -> int:
    return max(1, env_int("ASE_MAX_WS", 64))


def should_start_embedded_worker() -> bool:
    """In Docker we run the worker as a sibling process; API only tails."""
    if not env_bool("ASE_LIVE", True):
        return False
    if env_bool("ASE_SEPARATE_WORKER", False):
        return False
    return True
