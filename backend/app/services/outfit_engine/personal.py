"""Palette and body-shape scores from the confirmed profile (spec §5 step 3, §6). No AI.

These only change numbers. They never reach an LLM prompt, nor the reasons stored with an outfit,
because those are sent out with notifications.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from math import dist
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.body import BodyProfile, FitRule
from app.models.item import ClothingItem
from app.services.outfit_engine.colors import Lab, family_of, hex_to_lab
from app.utils.garment_vocabulary import COLOR_HEX, ITEM_ROLE

NEUTRAL = 0.5
# Distance in Lab at which a colour no longer counts as close to a swatch.
FAR = 35.0
# Colours next to the face matter most.
_ROLE_WEIGHT = {"base_top": 3, "full_body": 3, "mid_layer": 2, "outer_layer": 2, "suit": 2}
DARK_BELOW = 40.0
LIGHT_ABOVE = 70.0


def _role(item: ClothingItem) -> str | None:
    return ITEM_ROLE.get((item.type or "").lower())


def _lab(item: ClothingItem) -> Lab | None:
    value = COLOR_HEX.get(family_of(item) or "")
    return hex_to_lab(value) if value else None


def _closeness(color: Lab, swatches: tuple[Lab, ...]) -> float:
    nearest = min((dist(color, swatch) for swatch in swatches), default=FAR)
    return max(0.0, 1 - nearest / FAR)


@dataclass
class PersonalRules:
    best: tuple[Lab, ...] = ()
    avoid: tuple[Lab, ...] = ()
    fit_rules: tuple[FitRule, ...] = ()
    _colors: dict[UUID, float] = field(default_factory=dict, repr=False)
    _fits: dict[UUID, float] = field(default_factory=dict, repr=False)

    @classmethod
    def build(cls, profile: BodyProfile, fit_rules: Iterable[FitRule]) -> "PersonalRules":
        return cls(
            best=tuple(hex_to_lab(color["hex"]) for color in profile.best_colors),
            avoid=tuple(hex_to_lab(color["hex"]) for color in profile.avoid_colors),
            fit_rules=tuple(rule for rule in fit_rules if rule.shape == profile.shape),
        )

    def _color(self, item: ClothingItem) -> float:
        score = self._colors.get(item.id)
        if score is None:
            lab = _lab(item)
            score = NEUTRAL
            if lab:
                score += (_closeness(lab, self.best) - _closeness(lab, self.avoid)) / 2
            self._colors[item.id] = score
        return score

    def _matches(self, rule: FitRule, item: ClothingItem) -> bool:
        if rule.attribute == "any":
            return True
        if rule.attribute == "type":
            return (item.type or "").lower() == rule.value
        if rule.attribute == "fit":
            return (item.tags or {}).get("fit") == rule.value
        lab = _lab(item)
        if lab is None:
            return False
        return lab[0] < DARK_BELOW if rule.value == "dark" else lab[0] > LIGHT_ABOVE

    def _fit(self, item: ClothingItem) -> float:
        effect = self._fits.get(item.id)
        if effect is None:
            role = _role(item)
            effect = self._fits[item.id] = sum(
                rule.effect
                for rule in self.fit_rules
                if rule.role == role and self._matches(rule, item)
            )
        return effect

    def notes(self, item: ClothingItem) -> list[FitRule]:
        """The rules for this body shape that say something about this item."""
        return [r for r in self.fit_rules if r.role == _role(item) and self._matches(r, item)]

    def palette(self, clothes: list[ClothingItem]) -> float | None:
        if not (self.best or self.avoid) or not clothes:
            return None
        weights = [_ROLE_WEIGHT.get(_role(item) or "", 1) for item in clothes]
        total = sum(self._color(item) * w for item, w in zip(clothes, weights, strict=True))
        return total / sum(weights)

    def body(self, clothes: list[ClothingItem]) -> float | None:
        if not self.fit_rules or not clothes:
            return None
        return min(max(NEUTRAL + sum(map(self._fit, clothes)), 0.0), 1.0)


async def load_personal(db: AsyncSession, user_id: UUID) -> PersonalRules | None:
    """None until the user has confirmed a profile: a draft never counts."""
    profile = await db.get(BodyProfile, user_id)
    if profile is None or profile.confirmed_at is None:
        return None
    rules = await db.scalars(select(FitRule).where(FitRule.shape == profile.shape))
    return PersonalRules.build(profile, rules)
