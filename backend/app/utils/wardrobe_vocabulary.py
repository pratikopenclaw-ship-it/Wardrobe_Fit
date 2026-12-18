"""Fork vocabulary that upstream does not have: categories, care and the 1-5 formality scale."""

import json
from pathlib import Path

_DATA_DIR = Path(__file__).parent.parent / "data"
_DATA = json.loads((_DATA_DIR / "wardrobe_vocabulary.json").read_text())

CATEGORIES: tuple[str, ...] = tuple(_DATA["categories"])
CARE: tuple[str, ...] = tuple(_DATA["care"])
FORMALITY_LEVELS: dict[str, int] = dict(_DATA["formality_levels"])
TYPE_CATEGORY: dict[str, str] = {
    type_: category for category, types in _DATA["type_categories"].items() for type_ in types
}


def category_for(item_type: str | None) -> str | None:
    """The category a type belongs to, or None when the type is unknown."""
    return TYPE_CATEGORY.get((item_type or "").lower())


def load_seed(name: str) -> list[dict]:
    return json.loads((_DATA_DIR / "seeds" / f"{name}.json").read_text())
