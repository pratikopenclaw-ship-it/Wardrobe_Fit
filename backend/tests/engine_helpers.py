"""The seeded rules as plain objects, for engine tests without a database."""

import json
from pathlib import Path
from types import SimpleNamespace

from app.services.outfit_engine.colors import ColorRules
from app.services.outfit_engine.context import Occasion

_SEEDS = Path(__file__).resolve().parents[1] / "app" / "data" / "seeds"


def seed(name: str) -> list[SimpleNamespace]:
    return [SimpleNamespace(**row) for row in json.loads((_SEEDS / f"{name}.json").read_text())]


COLOR_RULES = ColorRules.build(seed("color_rules"))
OCCASIONS = {
    rule.key: Occasion.from_rule(
        SimpleNamespace(**vars(rule), top_repeat_days=7 if rule.key == "office" else 0)
    )
    for rule in seed("occasions")
}
