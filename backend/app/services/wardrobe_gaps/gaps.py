"""What is worth buying, best first (spec §8 steps 2 to 4)."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from math import dist
from uuid import uuid4

from app.models.item import ClothingItem
from app.models.shopping import Essential, PaletteCategory
from app.services.outfit_engine.candidates import formality_level
from app.services.outfit_engine.colors import family_of, hex_to_lab
from app.services.outfit_engine.context import role_of
from app.services.wardrobe_gaps.coverage import Coverage, is_footwear, makes_outfits
from app.utils.garment_vocabulary import COLOR_HEX
from app.utils.wardrobe_vocabulary import FORMALITY_LEVELS, category_for

_FAMILY_LAB = {family: hex_to_lab(value) for family, value in COLOR_HEX.items()}
# Stands in for "any colour", because it goes with everything.
_ANY_COLOUR = "navy"
NEAR_FACE = frozenset({"base_top", "full_body", "mid_layer", "outer_layer"})


@dataclass
class Gap:
    key: str
    source: str  # "essential" or "palette"
    name: str
    # The purchase as an item. It is never added to a session.
    item: ClothingItem
    color: str | None
    # The palette's own name for the colour, such as "Terracotta".
    color_name: str | None = None
    # None for accessories, which do not make an outfit.
    outfits: int | None = None
    by_occasion: dict[str, int] = field(default_factory=dict)
    avoid_color: bool = False

    @property
    def kind(self) -> str:
        if is_footwear(self.item):
            return "shoes"
        return "clothes" if makes_outfits(self.item) else "accessory"


def family_for_hex(value: str) -> str:
    """The colour family that looks most like this hex colour."""
    lab = hex_to_lab(value)
    return min(_FAMILY_LAB, key=lambda family: dist(lab, _FAMILY_LAB[family]))


def families(colors: Iterable[dict]) -> dict[str, str]:
    """Family -> name of the first palette colour in it."""
    found: dict[str, str] = {}
    for color in colors:
        found.setdefault(family_for_hex(color["hex"]), color["name"])
    return found


def _virtual(
    kind: str, color: str, formality: str, subtype: str | None = None, pattern: str | None = None
) -> ClothingItem:
    return ClothingItem(
        id=uuid4(),
        type=kind,
        subtype=subtype,
        category=category_for(kind),
        primary_color=color,
        colors=[color],
        pattern=pattern or "solid",
        formality=formality,
        occasions=[],
        season=[],
        style=[],
        tags={},
    )


def virtual_item(essential: Essential) -> ClothingItem:
    color = essential.colors[0] if essential.colors else _ANY_COLOUR
    return _virtual(
        essential.types[0], color, essential.formality, essential.subtype, essential.pattern
    )


def owns(items: Iterable[ClothingItem], essential: Essential) -> bool:
    """Whether one item is this essential. It may be one formality level lower than asked for, and
    tags the AI could not read count as fitting."""
    needed = FORMALITY_LEVELS[essential.formality] - 1
    wanted_subtype = (essential.subtype or "").lower()
    return any(
        (item.type or "").lower() in essential.types
        and (not essential.colors or family_of(item) in essential.colors)
        and (not wanted_subtype or (item.subtype or wanted_subtype).lower() == wanted_subtype)
        and (not essential.pattern or (item.pattern or essential.pattern) == essential.pattern)
        and (formality_level(item) or needed) >= needed
        for item in items
    )


def filled_by(
    item: ClothingItem,
    gaps: Iterable[Gap],
    essentials: Iterable[Essential],
    categories: Iterable[PaletteCategory],
) -> list[Gap]:
    """The open gaps this item would close."""
    closed = {f"essential:{e.key}" for e in essentials if owns([item], e)}
    kind, family = (item.type or "").lower(), family_of(item)
    closed |= {f"palette:{c.key}:{family}" for c in categories if kind in c.types}
    return [gap for gap in gaps if gap.key in closed]


def _palette_gaps(
    items: list[ClothingItem],
    categories: Iterable[PaletteCategory],
    best: dict[str, str],
    taken: set[tuple[str, str]],
) -> list[Gap]:
    found = []
    for category in categories:
        owned = {family_of(item) for item in items if (item.type or "").lower() in category.types}
        kind = category.types[0]
        for family, name in best.items():
            if family in category.colors and family not in owned and (kind, family) not in taken:
                found.append(
                    Gap(
                        key=f"palette:{category.key}:{family}",
                        source="palette",
                        name=category.name,
                        item=_virtual(kind, family, category.formality),
                        color=family,
                        color_name=name,
                    )
                )
    return found


def find_gaps(
    coverage: Coverage,
    essentials: Iterable[Essential],
    categories: Iterable[PaletteCategory],
    best_colors: Iterable[dict],
    avoid_colors: Iterable[dict],
    accessories: Iterable[ClothingItem] = (),
) -> list[Gap]:
    """Missing essentials and palette colours. `accessories` are owned items that coverage skips."""
    owned = [*coverage.items, *accessories]
    gaps = [
        Gap(
            key=f"essential:{essential.key}",
            source="essential",
            name=essential.name,
            item=virtual_item(essential),
            color=essential.colors[0] if essential.colors else None,
        )
        for essential in essentials
        if not owns(owned, essential)
    ]
    taken = {(gap.item.type, gap.color) for gap in gaps if gap.color}
    gaps += _palette_gaps(owned, categories, families(best_colors), taken)

    avoid = families(avoid_colors).keys() - families(best_colors).keys()
    for gap in gaps:
        gap.avoid_color = gap.color in avoid and role_of(gap.item) in NEAR_FACE
        if gap.kind != "accessory":
            unlocked = coverage.unlocks(gap.item)
            gap.outfits, gap.by_occasion = unlocked.total, unlocked.by_occasion
    # Accessories last, and essentials before palette colours that are worth the same.
    gaps.sort(key=lambda gap: (gap.outfits is None, -(gap.outfits or 0), gap.source))
    return gaps
