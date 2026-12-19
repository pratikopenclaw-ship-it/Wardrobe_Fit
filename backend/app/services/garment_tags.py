"""FORK: the spec §3 part of the tagging answer.

Model output is untrusted: every value is checked on its own, so one bad value is dropped and the
rest is kept.
"""

from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any, TypeVar

from pydantic import BaseModel, Field, field_validator

from app.models.item import ClothingItem
from app.models.wardrobe import OccasionRule
from app.services.garment_colors import parse_color_details, sync_color_details
from app.services.wash_rules import WashPolicy
from app.utils.garment_vocabulary import OCCASIONS
from app.utils.wardrobe_vocabulary import CARE, CATEGORIES, FORMALITY_LEVELS, category_for

if TYPE_CHECKING:
    from app.services.ai_service import ClothingTags

Tags = TypeVar("Tags", bound="ClothingTags")

RETRY_INSTRUCTION = (
    "That answer could not be used. Return ONLY the JSON object described above, with no other "
    "text. type and primary_color are required and must come from the lists."
)
_TEXT_KEYS = ("type", "subtype", "primary_color", "pattern", "material", "formality", "fit")
_LIST_KEYS = ("style", "season")
# Seen in a photo better than derived from the type: a gym T-shirt, a thermal vest.
_VISUAL_CATEGORIES = ("activewear", "innerwear")
_UNSET = (None, "", "unknown")


def _text(value: Any) -> str | None:
    if isinstance(value, list):
        value = next((v for v in value if isinstance(v, str)), None)
    return (value.strip() or None) if isinstance(value, str) else None


def _texts(value: Any) -> list[str]:
    values = value if isinstance(value, list) else [value]
    return [v.strip() for v in values if isinstance(v, str) and v.strip()]


class GarmentTags(BaseModel):
    category: str | None = None
    color_details: list[dict] = Field(default_factory=list)
    occasions: list[str] = Field(default_factory=list)
    care: str | None = None

    @field_validator("category", "care", mode="before")
    @classmethod
    def _known_word(cls, value: Any, info: Any) -> str | None:
        allowed = CATEGORIES if info.field_name == "category" else CARE
        word = (_text(value) or "").lower().replace(" ", "_").replace("-", "_")
        return word if word in allowed else None

    @field_validator("color_details", mode="before")
    @classmethod
    def _known_colors(cls, value: Any) -> list[dict]:
        return parse_color_details(value)

    @field_validator("occasions", mode="before")
    @classmethod
    def _known_occasions(cls, value: Any) -> list[str]:
        return list(dict.fromkeys(v.lower() for v in _texts(value) if v.lower() in OCCASIONS))


def read_answer(data: Any) -> tuple[dict[str, Any], GarmentTags]:
    """Split a decoded answer into upstream's fields, with safe types, and ours."""
    if not isinstance(data, dict):
        return {}, GarmentTags()
    raw_colors = data.get("colors")
    raw_colors = raw_colors if isinstance(raw_colors, list) else [raw_colors]
    garment = GarmentTags(
        category=data.get("category"),
        color_details=raw_colors,
        occasions=data.get("occasions"),
        care=data.get("care"),
    )
    upstream: dict[str, Any] = {key: _text(data.get(key)) for key in _TEXT_KEYS}
    upstream.update({key: _texts(data.get(key)) for key in _LIST_KEYS})
    if upstream["subtype"]:
        upstream["subtype"] = upstream["subtype"][:50]
    upstream["colors"] = [color["family"] for color in garment.color_details]
    if upstream["primary_color"] is None and upstream["colors"]:
        upstream["primary_color"] = upstream["colors"][0]
    return upstream, garment


def is_complete(tags: "ClothingTags") -> bool:
    return tags.type not in _UNSET and tags.primary_color not in _UNSET


def fill_missing(first: Tags, second: Tags) -> Tags:
    """The first answer with its gaps filled from the second."""
    merged = first.model_copy(deep=True)
    for target, source in ((merged, second), (merged.garment, second.garment)):
        for field in type(target).model_fields:
            if field in ("garment", "confidence", "logprobs_confidence", "raw_response"):
                continue
            if getattr(target, field) in (None, "", "unknown", []):
                setattr(target, field, getattr(source, field))
    if merged.type not in _UNSET:
        merged.unrecognized_type = None
    if second.has_content():
        merged.raw_response = second.raw_response
    return merged


def resolve_category(item_type: str | None, seen: str | None) -> str | None:
    """The type decides the category, except where only the photo can tell."""
    derived = category_for(item_type)
    if derived is None or (seen in _VISUAL_CATEGORIES and derived in ("top", "bottom")):
        return seen
    return derived


def fitting_occasions(
    item: ClothingItem, suggested: Iterable[str], rules: Iterable[OccasionRule]
) -> list[str]:
    """The suggested occasions whose own rule allows the item, e.g. no jeans for the gym."""
    by_key = {rule.key: rule for rule in rules}
    level = FORMALITY_LEVELS.get(item.formality or "")

    def fits(rule: OccasionRule | None) -> bool:
        return (
            rule is not None
            and item.type not in rule.excluded_types
            and (item.category is None or item.category in rule.allowed_categories)
            and (level is None or rule.formality_min <= level <= rule.formality_max)
        )

    return [key for key in suggested if fits(by_key.get(key))]


def apply_garment_tags(
    item: ClothingItem,
    garment: GarmentTags,
    policy: WashPolicy,
    rules: Iterable[OccasionRule],
    *,
    may_set: Callable[[str, Any, Any], bool],
) -> None:
    """Write our tags to an item upstream's tags were just written to, under the same guard."""
    category = resolve_category(item.type, garment.category)
    if may_set("category", item.category, category):
        item.category = category
    occasions = fitting_occasions(item, garment.occasions, rules)
    if may_set("occasions", item.occasions, occasions):
        item.occasions = occasions
    # A photo rarely shows how to wash something, so a guess may only ask for more care than the
    # rule does: a blazer must not end up in the machine because the model said so.
    rule_care = policy.evaluate(item.type, item.subtype, item.category).care
    if (
        garment.care in ("hand", "dry_clean")
        and rule_care == "machine"
        and may_set("care", item.care, garment.care)
    ):
        item.care = garment.care
    item.color_details = sync_color_details(garment.color_details, item.colors or [])
    item.needs_review = item.type in _UNSET or item.primary_color in _UNSET
    policy.apply(item)
