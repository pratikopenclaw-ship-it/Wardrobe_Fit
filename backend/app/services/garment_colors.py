"""FORK: the spec §3 colour list ({hex, name, family, share}) kept in step with upstream's colours."""

import json
import re
from typing import Any

from app.utils.garment_vocabulary import _VOCABULARY_PATH, normalize_color

MAX_COLORS = 5
_FAMILY_HEX: dict[str, str] = {
    entry["value"]: entry["hex"].lower()
    for entry in json.loads(_VOCABULARY_PATH.read_text())["colors"]
}
_HEX = re.compile(r"#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})")


def _clean_hex(value: Any) -> str | None:
    match = _HEX.fullmatch(value.strip()) if isinstance(value, str) else None
    if not match:
        return None
    digits = match.group(1).lower()
    return "#" + (digits if len(digits) == 6 else "".join(d * 2 for d in digits))


def _clean_share(value: Any) -> float | None:
    if isinstance(value, str):
        value = value.strip().rstrip("%")
    if isinstance(value, bool):
        return None
    try:
        share = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return share if 0 < share <= 100 else None


def _with_shares(colors: list[dict]) -> list[dict]:
    """Shares as whole percentages that add up to 100, or none at all when any is missing."""
    shares = [color["share"] for color in colors]
    if not colors or any(share is None for share in shares):
        return [{**color, "share": None} for color in colors]
    total = sum(shares)
    rounded = [max(1, round(share * 100 / total)) for share in shares]
    rounded[rounded.index(max(rounded))] += 100 - sum(rounded)
    return [{**color, "share": share} for color, share in zip(colors, rounded, strict=True)]


def parse_color_details(values: Any) -> list[dict]:
    """Read the model's colour list: plain names or objects. Entries with no known family go."""
    if not isinstance(values, list):
        return []
    found: dict[str, dict] = {}
    for value in values:
        entry = value if isinstance(value, dict) else {"name": value}
        names = [n for n in (entry.get("family"), entry.get("name")) if isinstance(n, str)]
        family = next((c for c in map(normalize_color, names) if c), None)
        if family is None:
            continue
        share = _clean_share(entry.get("share"))
        if family in found:
            known = found[family]["share"]
            found[family]["share"] = known + share if known and share else known or share
            continue
        name = entry.get("name")
        found[family] = {
            "hex": _clean_hex(entry.get("hex")) or _FAMILY_HEX[family],
            "name": name.strip().lower()[:50] if isinstance(name, str) and name.strip() else family,
            "family": family,
            "share": share,
        }
    return _with_shares(list(found.values())[:MAX_COLORS])


def sync_color_details(details: list[dict] | None, colors: list[str]) -> list[dict]:
    """The details for exactly these colours, in this order, keeping what is known about each."""
    known = {detail["family"]: detail for detail in details or []}
    if [detail["family"] for detail in details or []] == list(colors):
        return list(details or [])
    return _with_shares(
        [
            known.get(color)
            or {"hex": _FAMILY_HEX.get(color), "name": color, "family": color, "share": None}
            for color in colors
        ]
    )
