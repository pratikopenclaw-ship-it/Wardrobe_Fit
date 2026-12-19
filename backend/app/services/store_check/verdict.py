"""Buy, maybe or skip, from rules alone. No database, no AI, and nothing here is sent anywhere."""

from dataclasses import dataclass
from decimal import Decimal

from app.models.item import ClothingItem
from app.services.outfit_engine.colors import delta_e, family_of, is_neutral, is_patterned
from app.services.outfit_engine.context import role_of
from app.services.outfit_engine.personal import PersonalRules
from app.services.wardrobe_gaps.coverage import is_footwear, makes_outfits
from app.services.wardrobe_gaps.gaps import NEAR_FACE, families, filled_by
from app.services.wardrobe_gaps.service import Analysis
from app.utils.garment_vocabulary import COLOR_HEX
from app.utils.wardrobe_vocabulary import category_for

BUY_FROM = 2
SKIP_UP_TO = -1
MAX_REASONS = 4
MAX_DUPLICATES = 4


@dataclass
class Reason:
    """`points` is how much it speaks for (above 0) or against the purchase."""

    code: str
    points: int = 0
    count: int | None = None
    text: str | None = None

    def as_dict(self) -> dict:
        good = None if self.points == 0 else self.points > 0
        return {"code": self.code, "good": good, "count": self.count, "text": self.text}


def _hex(item: ClothingItem) -> str | None:
    family = family_of(item)
    seen = (d.get("hex") for d in item.color_details or [] if d.get("family") == family)
    return next((value for value in seen if value), None) or COLOR_HEX.get(family or "")


def find_duplicates(
    item: ClothingItem, owned: list[ClothingItem], limit: float
) -> list[ClothingItem]:
    """The same kind of garment in a colour that looks the same, closest first."""
    color = _hex(item)
    if color is None:
        return []
    kind, subtype = (item.type or "").lower(), (item.subtype or "").lower()
    found = []
    for other in owned:
        other_color, other_subtype = _hex(other), (other.subtype or "").lower()
        if (
            (other.type or "").lower() == kind
            # A missing subtype may be the same one.
            and (not subtype or not other_subtype or subtype == other_subtype)
            # A striped shirt is no duplicate of a plain one.
            and is_patterned(other) == is_patterned(item)
            and other_color is not None
            and (distance := delta_e(color, other_color)) < limit
        ):
            found.append((distance, other))
    return [other for _, other in sorted(found, key=lambda pair: pair[0])]


def _palette(item: ClothingItem, analysis: Analysis) -> str | None:
    """best, avoid, neutral or other. None without a confirmed body profile."""
    if not (analysis.best_colors or analysis.avoid_colors):
        return None
    family = family_of(item)
    if family in families(analysis.best_colors):
        return "best"
    if family in families(analysis.avoid_colors):
        return "avoid"
    return "neutral" if is_neutral(item, analysis.colors) else "other"


def _outfit_reason(item: ClothingItem, total: int | None, minimum: float) -> Reason:
    if total is None:
        return Reason("accessory")
    if is_footwear(item):
        return Reason("completes", 2, total) if total else Reason("shoes_covered", -1)
    if total == 0:
        return Reason("no_outfits", -2)
    return Reason("outfits", 2, total) if total >= minimum else Reason("few_outfits", 0, total)


def evaluate(
    item: ClothingItem, analysis: Analysis, personal: PersonalRules | None, price: Decimal | None
) -> dict:
    """The result as it is stored with the check."""
    limits = analysis.limits
    duplicates = find_duplicates(item, analysis.items, limits["duplicate_delta_e"])
    unlocked = analysis.coverage.unlocks(item) if makes_outfits(item) else None
    total = unlocked.total if unlocked else None
    gaps = filled_by(item, analysis.gaps, analysis.essentials, analysis.categories)
    palette = _palette(item, analysis)
    notes = personal.notes(item) if personal else []

    reasons = [
        Reason("duplicate", -4, len(duplicates)) if duplicates else Reason("nothing_like_it"),
        _outfit_reason(item, total, limits["check_min_outfits"]),
    ]
    if gaps:
        reasons.append(Reason("gap", 2))
    if palette == "avoid":
        # Away from the face a colour matters little.
        near_face = role_of(item) in NEAR_FACE
        reasons.append(Reason("color_avoid", -2) if near_face else Reason("color_avoid_far"))
    elif palette:
        reasons.append(Reason(f"color_{palette}", 1 if palette == "best" else 0))
    effect = sum(note.effect for note in notes)
    if effect:
        strongest = max(notes, key=lambda note: note.effect * (1 if effect > 0 else -1))
        reasons.append(Reason("fit_good" if effect > 0 else "fit_bad", 1 if effect > 0 else -1))
        reasons[-1].text = strongest.advice

    score = sum(reason.points for reason in reasons)
    reasons.sort(key=lambda reason: -abs(reason.points))
    category = item.category or category_for(item.type)
    wears = limits.get(f"wears_{category}") or None
    return {
        "verdict": "buy" if score >= BUY_FROM else "skip" if score <= SKIP_UP_TO else "maybe",
        "reasons": [reason.as_dict() for reason in reasons[:MAX_REASONS]],
        "duplicate_ids": [str(other.id) for other in duplicates[:MAX_DUPLICATES]],
        "outfits": total,
        "by_occasion": unlocked.by_occasion if unlocked else {},
        "palette": palette,
        "fit": [{"advice": note.advice, "good": note.effect > 0} for note in notes],
        "gaps": [
            {"key": g.key, "source": g.source, "name": g.name, "color_name": g.color_name}
            for g in gaps
        ],
        "wears_per_year": int(wears) if wears else None,
        "cost_per_wear": round(float(price) / wears, 2) if price and wears else None,
    }
