"""Build wearable combinations (spec §5 step 2)."""

from collections import defaultdict
from collections.abc import Callable, Iterator
from itertools import product

from app.models.item import ClothingItem
from app.services.item_scorer import scoring_temp_range, temperature_band
from app.services.outfit_engine.context import EngineContext, role_of
from app.utils.clothing import _regions, _slots_for_type
from app.utils.garment_vocabulary import LAYERABLE_TOP_TYPES, WORN_ALONE_TYPES
from app.utils.wardrobe_vocabulary import category_for

Combo = tuple[ClothingItem, ...]

MAX_TOPS = 12
MAX_LAYERED_TOPS = 6
MAX_LAYERS = 4
MAX_BOTTOMS = 8
MAX_SETS = 8
MAX_FOOTWEAR = 5
MAX_OUTER = 4

_ETHNIC = frozenset({"ethnic_top", "ethnic_bottom", "ethnic_set"})
# Tops that work under a suit or tie. Sweaters and T-shirts do not.
_SUIT_TOPS = frozenset({"shirt", "blouse", "polo"})
_COATS = frozenset({"coat", "jacket", "poncho"})
_ETHNIC_JACKETS = frozenset({"nehru-jacket", "bandhgala"})


def type_of(item: ClothingItem) -> str:
    return (item.type or "").lower()


def is_layer(item: ClothingItem) -> bool:
    """Goes over a plain top: a sweater, hoodie, cardigan or waistcoat."""
    return type_of(item) in LAYERABLE_TOP_TYPES or role_of(item) == "mid_layer"


def is_plain_top(item: ClothingItem) -> bool:
    return role_of(item) == "base_top" and not is_layer(item)


def low_band(context: EngineContext) -> str:
    """The temperature band of the coldest part of the day, which decides about layers."""
    window = scoring_temp_range(context.weather)
    return temperature_band(
        window[0] if window else context.weather.temperature, context.preferences
    )


def goes_together(items: Combo) -> bool:
    """One garment per body slot, upper and lower body dressed, and no odd style mixes."""
    claimed: set[str] = set()
    for item in items:
        slots = _slots_for_type(type_of(item))
        if slots & claimed:
            return False
        claimed |= slots
    if not {"upper", "lower"} <= set().union(*(_regions(type_of(item)) for item in items)):
        return False

    types = {type_of(item) for item in items}
    categories = {item.category or category_for(item.type) for item in items}
    if "ethnic_bottom" in categories and "ethnic_top" not in categories:
        return False
    if "mojari" in types and not categories & _ETHNIC:
        return False
    if "ethnic_set" in categories and any(
        role_of(item) in ("outer_layer", "mid_layer", "bottom") for item in items
    ):
        return False
    if types & _ETHNIC_JACKETS and not types & {"kurta", "shirt"}:
        return False
    if "kurta" in types and any(is_layer(item) for item in items):
        return False
    if "suit" in types:
        outer = {type_of(item) for item in items if role_of(item) == "outer_layer"}
        return bool(types & _SUIT_TOPS) and outer <= _COATS and "hoodie" not in types
    return True


def build_combinations(
    items: list[ClothingItem],
    context: EngineContext,
    rank: Callable[[ClothingItem], float],
    include: list[ClothingItem] | None = None,
) -> Iterator[Combo]:
    """Every sensible combination of the best items per slot. `include` is in all of them."""
    include = include or []
    required = {item.id for item in include if _slots_for_type(type_of(item))}
    by_group: defaultdict[str, list[ClothingItem]] = defaultdict(list)
    for item in sorted({i.id: i for i in [*items, *include]}.values(), key=rank, reverse=True):
        group = "layer" if is_layer(item) else role_of(item) or ""
        by_group[group].append(item)

    def best(group: str, limit: int) -> list[ClothingItem]:
        options = by_group[group]
        forced = [item for item in options if item.id in required]
        return forced or options[:limit]

    band = low_band(context)
    tops = best("base_top", MAX_TOPS)
    layers = best("layer", MAX_LAYERS)
    alone = [i for i in layers if type_of(i) in WORN_ALONE_TYPES | LAYERABLE_TOP_TYPES]
    layers_forced = any(item.id in required for item in layers)

    uppers: list[Combo] = [(top,) for top in tops]
    if band != "hot" or layers_forced:
        uppers += [(layer,) for layer in alone]
        uppers += [(t, layer) for t, layer in product(tops[:MAX_LAYERED_TOPS], layers)]

    bodies: list[Combo] = [(u, (b,)) for u in uppers for b in best("bottom", MAX_BOTTOMS)]
    bodies += [((t,), (s,)) for t in tops for s in best("suit", MAX_SETS)]
    bodies += [((), (s,)) for s in best("full_body", MAX_SETS)]

    footwear: list[Combo] = [(shoe,) for shoe in best("footwear", MAX_FOOTWEAR)] or [()]
    outer = best("outer_layer", MAX_OUTER)
    outers: list[Combo] = [(piece,) for piece in outer]
    if not any(item.id in required for item in outer):
        # In the cold an outfit without a coat is kept too: not every set takes one, and the
        # score already prefers the warm ones.
        outers = [()] + (outers if band != "hot" else [])

    for (upper, lower), over, shoes in product(bodies, outers, footwear):
        combo = (*upper, *lower, *over, *shoes)
        if required <= {item.id for item in combo} and goes_together(combo):
            yield combo


_WARM = frozenset({"scarf", "hat"})


def pick_accessory(
    combo: Combo, items: list[ClothingItem], context: EngineContext, rank
) -> ClothingItem | None:
    """At most one accessory: warm in the cold, a tie for formal shirts, else belt or watch."""
    types = {type_of(item) for item in combo}
    categories = {item.category or category_for(item.type) for item in combo}
    wanted: list[str] = []
    if low_band(context) == "cold":
        wanted += sorted(_WARM, reverse=True)
    if context.occasion.formality_min >= 4 and "shirt" in types and types & {"suit", "blazer"}:
        wanted.insert(0, "tie")
    if not categories & _ETHNIC and types & {"pants", "jeans", "suit"}:
        wanted.append("belt")
    wanted.append("watch")
    for kind in wanted:
        options = [item for item in items if type_of(item) == kind]
        if options:
            return max(options, key=lambda item: rank((*combo, item)))
    return None
