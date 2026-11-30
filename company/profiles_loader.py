"""Load company profile YAML files — source of truth for the listing universe."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from company.sector import Sector

PROFILES_DIR = Path(__file__).resolve().parent / "profiles"

REQUIRED_FIELDS = (
    "symbol",
    "name",
    "sector",
    "style",
    "tagline",
    "writeup",
    "products",
    "rivals",
    "substitutes",
    "cash",
    "debt",
    "earnings",
    "revenue",
    "book",
    "shares",
    "dividend_yield",
)

PUBLIC_FIELDS = (
    "symbol",
    "name",
    "sector",
    "style",
    "tagline",
    "writeup",
    "products",
    "rivals",
    "substitutes",
    "headline_aliases",
)

STYLES = frozenset({"growth", "value", "defensive", "cyclical"})
PRIVATE_SEED_KEYS = frozenset(
    {"cash", "debt", "earnings", "revenue", "book", "shares", "dividend_yield"}
)


class ProfileError(ValueError):
    pass


def _normalize(raw: dict[str, Any], path: Path) -> dict[str, Any]:
    missing = [k for k in REQUIRED_FIELDS if k not in raw]
    if missing:
        raise ProfileError(f"{path.name}: missing fields {missing}")

    symbol = str(raw["symbol"]).upper().strip()
    sector = str(raw["sector"]).strip()
    style = str(raw["style"]).strip().lower()

    if sector not in Sector.SECTORS:
        raise ProfileError(f"{path.name}: unknown sector {sector!r}")
    if style not in STYLES:
        raise ProfileError(f"{path.name}: unknown style {style!r}")
    if path.stem.upper() != symbol:
        raise ProfileError(f"{path.name}: filename stem must match symbol {symbol}")

    products = list(raw.get("products") or [])
    rivals = [str(s).upper() for s in (raw.get("rivals") or [])]
    substitutes = [str(s).upper() for s in (raw.get("substitutes") or [])]
    aliases = list(raw.get("headline_aliases") or [])

    return {
        "symbol": symbol,
        "name": str(raw["name"]).strip(),
        "sector": sector,
        "style": style,
        "tagline": str(raw["tagline"]).strip(),
        "writeup": str(raw["writeup"]).strip(),
        "products": products,
        "rivals": rivals,
        "substitutes": substitutes,
        "headline_aliases": aliases,
        "cash": float(raw["cash"]),
        "debt": float(raw["debt"]),
        "earnings": float(raw["earnings"]),
        "revenue": float(raw["revenue"]),
        "book": float(raw["book"]),
        "shares": int(raw["shares"]),
        "dividend_yield": float(raw["dividend_yield"]),
    }


def public_slice(profile: dict[str, Any]) -> dict[str, Any]:
    """Observation-safe listing payload (no seed fundamentals)."""
    out = {k: profile[k] for k in PUBLIC_FIELDS if k in profile}
    for banned in PRIVATE_SEED_KEYS:
        out.pop(banned, None)
    return out


@lru_cache(maxsize=1)
def load_all_profiles(profiles_dir: str | None = None) -> dict[str, dict[str, Any]]:
    root = Path(profiles_dir) if profiles_dir else PROFILES_DIR
    if not root.is_dir():
        raise ProfileError(f"profiles directory missing: {root}")

    profiles: dict[str, dict[str, Any]] = {}
    for path in sorted(root.glob("*.yaml")):
        with path.open("r", encoding="utf-8") as fh:
            raw = yaml.safe_load(fh) or {}
        if not isinstance(raw, dict):
            raise ProfileError(f"{path.name}: root must be a mapping")
        profile = _normalize(raw, path)
        if profile["symbol"] in profiles:
            raise ProfileError(f"duplicate symbol {profile['symbol']}")
        profiles[profile["symbol"]] = profile

    if not profiles:
        raise ProfileError(f"no profiles found in {root}")

    # Validate rival / substitute references and sector counts.
    for sym, p in profiles.items():
        for ref in p["rivals"] + p["substitutes"]:
            if ref not in profiles:
                raise ProfileError(f"{sym}: unknown reference {ref}")
            if ref == sym:
                raise ProfileError(f"{sym}: cannot reference itself")
        for rival in p["rivals"]:
            if profiles[rival]["sector"] != p["sector"]:
                raise ProfileError(f"{sym}: rival {rival} must be same sector")

    by_sector: dict[str, int] = {}
    for p in profiles.values():
        by_sector[p["sector"]] = by_sector.get(p["sector"], 0) + 1
    expected = set(Sector.SECTORS)
    missing_sectors = expected - set(by_sector)
    if missing_sectors:
        raise ProfileError(f"missing sectors: {sorted(missing_sectors)}")
    for sector, count in by_sector.items():
        if count != 4:
            raise ProfileError(f"sector {sector} has {count} listings; expected 4")

    return profiles


def get_profile(symbol: str, profiles_dir: str | None = None) -> dict[str, Any]:
    profiles = load_all_profiles(profiles_dir)
    key = symbol.upper()
    if key not in profiles:
        raise KeyError(key)
    return profiles[key]


def clear_profile_cache() -> None:
    load_all_profiles.cache_clear()


def build_companies_from_profiles(profiles_dir: str | None = None):
    from company.company import Company

    profiles = load_all_profiles(profiles_dir)
    companies = {}
    for sym, p in profiles.items():
        company = Company(
            p["name"],
            p["sector"],
            p["cash"],
            p["debt"],
            p["earnings"],
            p["revenue"],
            p["book"],
            p["shares"],
            p["dividend_yield"],
            symbol=sym,
        )
        company.style = p["style"]
        company.profile = p
        companies[sym] = company
    return companies
