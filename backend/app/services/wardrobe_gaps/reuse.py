"""Items that match nothing (spec §9). Only a list: nothing in here changes an item."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from uuid import UUID

from app.models.item import ClothingItem
from app.services.outfit_engine.colors import family_of
from app.services.wardrobe_gaps.coverage import Coverage
from app.services.wardrobe_gaps.gaps import Gap, families

MAX_RESCUE = 2


@dataclass
class Candidate:
    item: ClothingItem
    outfits: int
    idle_days: int | None  # None: never worn
    avoid_color: bool
    # What to buy to make it work, and how many outfits with this item that would give.
    rescue: list[tuple[Gap, int]] = field(default_factory=list)


def find_candidates(
    coverage: Coverage,
    gaps: Iterable[Gap],
    limits: dict[str, float],
    today: date,
    snoozed: set[UUID],
    avoid_colors: Iterable[dict],
) -> list[Candidate]:
    if not coverage.occasions:
        return []
    avoid = families(avoid_colors)
    buyable = [gap for gap in gaps if gap.kind == "clothes"]
    found = []
    for item in coverage.items:
        idle = (today - item.last_worn_at).days if item.last_worn_at else None
        outfits = coverage.uses(item)
        if (
            item.id in snoozed
            or outfits >= limits["reuse_min_outfits"]
            or (idle is not None and idle < limits["reuse_idle_days"])
        ):
            continue
        rescue = [(gap, coverage.unlocks(gap.item, with_item=item).total) for gap in buyable]
        rescue = sorted((r for r in rescue if r[1]), key=lambda r: r[1], reverse=True)
        found.append(Candidate(item, outfits, idle, family_of(item) in avoid, rescue[:MAX_RESCUE]))
    found.sort(key=lambda c: (not c.avoid_color, c.outfits))
    return found
