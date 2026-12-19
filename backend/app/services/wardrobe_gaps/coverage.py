"""Which outfits a wardrobe can make at all (spec §8 step 1).

An outfit is a top and a bottom or a set, with at most one layer and one jacket: a layer is either
the top itself or goes over one, and a jacket only goes over a body without an extra layer. It has
to meet an occasion's dress code in full, and its colours must not clash. Weather, laundry and the
repeat rules do not matter, because the question is what the wardrobe owns.

Shoes are counted apart: with no shoes at all every number would be 0, and each extra pair would
multiply all of them.
"""

from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from uuid import UUID

from app.models.item import ClothingItem
from app.services.outfit_engine.candidates import category_fits, formality_gap
from app.services.outfit_engine.colors import ColorRules, family_of, harmony
from app.services.outfit_engine.combine import Combo, goes_together, is_layer, type_of
from app.services.outfit_engine.context import CORE_ROLES, Occasion, role_of
from app.utils.wardrobe_vocabulary import category_for

_BODIES = (("base_top", "bottom"), ("layer", "bottom"), ("base_top", "suit"), ("full_body",))
_SHAPES = (
    *_BODIES,
    *((*body, "outer_layer") for body in _BODIES),
    ("base_top", "layer", "bottom"),
)


@dataclass
class Unlocked:
    """Outfits an item adds. For shoes: the outfits that had none so far."""

    total: int = 0
    by_occasion: dict[str, int] = field(default_factory=dict)


def is_footwear(item: ClothingItem) -> bool:
    return role_of(item) == "footwear"


def makes_outfits(item: ClothingItem) -> bool:
    """False for belts, socks and the like, which no outfit depends on."""
    return role_of(item) in CORE_ROLES


def _group(item: ClothingItem) -> str:
    return "layer" if is_layer(item) else role_of(item) or ""


def _is_ethnic(item: ClothingItem) -> bool:
    return (item.category or category_for(item.type) or "").startswith("ethnic")


class Coverage:
    """Counts every outfit once. Each item carries a bit per occasion it fits, and an outfit suits
    the occasions all of its items have in common."""

    def __init__(
        self,
        items: Iterable[ClothingItem],
        occasions: Iterable[Occasion],
        colors: ColorRules,
        min_harmony: float,
    ):
        self.items = [item for item in items if makes_outfits(item)]
        self.occasions = list(occasions)
        self._colors = colors
        self._min_harmony = min_harmony
        self._masks: dict[UUID, int] = {}
        self._valid: dict[tuple, bool] = {}
        self._groups: defaultdict[str, list[ClothingItem]] = defaultdict(list)
        for item in self.items:
            if self._mask(item):
                self._groups[_group(item)].append(item)

        self._uses: Counter[UUID] = Counter()
        # Outfits per (occasion bits, has ethnic clothes), which is all that shoes depend on.
        self._kinds: Counter[tuple[int, bool]] = Counter()
        for combo, mask in self._combos(self._groups):
            self._kinds[mask, any(map(_is_ethnic, combo))] += 1
            self._uses.update(item.id for item in combo)

        self._shod = 0
        for shoe in self._groups["footwear"]:
            self._shod |= self._mask(shoe)
        self.outfits = {
            occasion.key: sum(n for (mask, _), n in self._kinds.items() if mask >> bit & 1)
            for bit, occasion in enumerate(self.occasions)
        }
        self.has_shoes = {
            occasion.key: bool(self._shod >> bit & 1) for bit, occasion in enumerate(self.occasions)
        }

    def _mask(self, item: ClothingItem) -> int:
        mask = self._masks.get(item.id)
        if mask is None:
            mask = self._masks[item.id] = sum(
                1 << bit
                for bit, occasion in enumerate(self.occasions)
                if category_fits(item, occasion) and formality_gap(item, occasion) == 0
            )
        return mask

    def _is_valid(self, combo: Combo) -> bool:
        key = tuple((i.type, i.subtype, i.category, family_of(i), i.pattern) for i in combo)
        valid = self._valid.get(key)
        if valid is None:
            valid = self._valid[key] = (
                goes_together(combo) and harmony(list(combo), self._colors) >= self._min_harmony
            )
        return valid

    def _combos(
        self, groups: dict[str, list[ClothingItem]], needed: frozenset[str] = frozenset()
    ) -> Iterator[tuple[Combo, int]]:
        """Every valid outfit and its occasions, of the shapes that use all `needed` groups."""

        def extend(shape: tuple[str, ...], combo: Combo, mask: int):
            if not shape:
                if self._is_valid(combo):
                    yield combo, mask
                return
            for item in groups.get(shape[0], ()):
                if common := mask & self._mask(item):
                    yield from extend(shape[1:], (*combo, item), common)

        for shape in _SHAPES:
            if needed <= set(shape):
                yield from extend(shape, (), (1 << len(self.occasions)) - 1)

    def _shoe_uses(self, shoe: ClothingItem, occasions: int) -> Counter[int]:
        """How many outfits these shoes go with, per set of shared occasions."""
        only_ethnic = type_of(shoe) == "mojari"
        shared: Counter[int] = Counter()
        for (mask, ethnic), count in self._kinds.items():
            if (common := mask & occasions) and (ethnic or not only_ethnic):
                shared[common] += count
        return shared

    def uses(self, item: ClothingItem) -> int:
        """In how many outfits an owned item can take part, for any occasion."""
        if is_footwear(item):
            return self._shoe_uses(item, self._mask(item)).total()
        return self._uses[item.id]

    def unlocks(self, new: ClothingItem, with_item: ClothingItem | None = None) -> Unlocked:
        """The outfits a new item would add, or only those it makes together with `with_item`."""
        masks: Counter[int] = Counter()
        if is_footwear(new):
            masks = self._shoe_uses(new, self._mask(new) & ~self._shod)
        elif with_item is not None and is_footwear(with_item):
            added = self._added(new)
            for mask, count in added.items():
                if common := mask & self._mask(with_item):
                    masks[common] += count
        else:
            masks = self._added(new, with_item)
        return Unlocked(
            total=masks.total(),
            by_occasion={
                occasion.key: count
                for bit, occasion in enumerate(self.occasions)
                if (count := sum(n for mask, n in masks.items() if mask >> bit & 1))
            },
        )

    def _added(self, new: ClothingItem, with_item: ClothingItem | None = None) -> Counter[int]:
        fixed = {_group(new): [new]}
        if with_item is not None:
            if _group(with_item) in fixed:
                return Counter()
            fixed[_group(with_item)] = [with_item]
        groups = {**self._groups, **fixed}
        return Counter(mask for _, mask in self._combos(groups, frozenset(fixed)))
