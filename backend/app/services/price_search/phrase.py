"""The search phrase, built from what the check says the item is: garment words only."""

import json
from pathlib import Path

_TERMS = json.loads(
    (Path(__file__).resolve().parents[2] / "data" / "search_terms.json").read_text()
)
MAX_LENGTH = 120


def clean(phrase: str) -> str:
    return " ".join(phrase.split())[:MAX_LENGTH].strip()


def same(a: str, b: str) -> bool:
    return clean(a).casefold() == clean(b).casefold()


def suggest(country: str, tags: dict) -> str:
    """`navy slim fit cotton chinos men` for India, `Herren Chino dunkelblau Slim Fit Baumwolle`."""
    terms = _TERMS[country]
    words = terms["shopping"]
    kind, subtype = tags.get("type") or "", (tags.get("subtype") or "").lower()
    if not kind or kind == "unknown":
        return ""
    garment = terms["subtypes"].get(subtype) or terms["garments"].get(kind, kind)
    fit = (tags.get("tags") or {}).get("fit")
    text = words["pattern"].format(
        garment=garment,
        color=terms["colors"].get(tags.get("primary_color") or "", ""),
        fit=words["fits"].get(fit or "", ""),
        material=words["materials"].get(tags.get("material") or "", ""),
    )
    return clean(text)
