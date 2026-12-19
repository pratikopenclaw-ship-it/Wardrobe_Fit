"""FORK: the tag-schema validator and the single retry, with malformed AI answers."""

import json
from decimal import Decimal
from unittest.mock import patch

import pytest

from app.models.item import ClothingItem
from app.models.wardrobe import OccasionRule, WashRule
from app.services.ai_privacy import PrivacyClass
from app.services.ai_service import AIService, AIUnusableResponseError
from app.services.garment_colors import parse_color_details, sync_color_details
from app.services.garment_tags import (
    GarmentTags,
    apply_garment_tags,
    fitting_occasions,
    resolve_category,
)
from app.services.wash_rules import WashPolicy
from app.utils.wardrobe_vocabulary import load_seed

GOOD = {
    "type": "shirt",
    "category": "top",
    "primary_color": "navy",
    "colors": [
        {"hex": "#1B2A4A", "name": "Dark Navy", "family": "navy", "share": 80},
        {"hex": "#fff", "name": "white", "family": "white", "share": 20},
    ],
    "pattern": "striped",
    "formality": "smart-casual",
    "style": ["classic"],
    "season": ["summer"],
    "occasions": ["office", "date"],
    "care": "machine",
}


def parse(text):
    return AIService()._parse_tags_from_response(text)


@pytest.mark.parametrize(
    "text",
    [
        json.dumps(GOOD),
        f"```json\n{json.dumps(GOOD)}\n```",
        f"Sure! Here are the tags: {json.dumps(GOOD)} Hope that helps.",
        json.dumps([GOOD]),
    ],
)
def test_reads_the_schema_in_any_wrapping(text):
    tags = parse(text)
    assert (tags.type, tags.primary_color, tags.colors) == ("shirt", "navy", ["navy", "white"])
    assert tags.garment.category == "top"
    assert tags.garment.occasions == ["office", "date"]
    assert tags.garment.color_details == [
        {"hex": "#1b2a4a", "name": "dark navy", "family": "navy", "share": 80},
        {"hex": "#ffffff", "name": "white", "family": "white", "share": 20},
    ]


def test_wrong_types_are_dropped_one_by_one():
    tags = parse(
        json.dumps(
            {
                "type": ["shirt"],
                "primary_color": 7,
                "colors": [{"family": "navy", "hex": 12, "share": "a lot"}, 5, None, "plaid"],
                "pattern": {"a": 1},
                "formality": 4,
                "style": "classic",
                "season": [1, "summer"],
                "fit": True,
                "category": "hat stand",
                "occasions": ["office", 3, "moon landing"],
                "care": ["hand"],
            }
        )
    )
    assert (tags.type, tags.primary_color) == ("shirt", "navy")
    assert (tags.pattern, tags.formality, tags.fit) == (None, None, None)
    assert (tags.style, tags.season) == (["classic"], ["summer"])
    assert tags.garment == GarmentTags(
        color_details=[{"hex": "#1b2a4a", "name": "navy", "family": "navy", "share": None}],
        occasions=["office"],
        care="hand",
    )


@pytest.mark.parametrize("text", ["5", "true", '"shirt"', "[1, 2]", "[]", "not json", "{oops"])
def test_answers_that_are_no_object_give_empty_tags(text):
    assert parse(text).has_content() is False


def test_shares_add_up_to_100():
    details = parse_color_details([{"family": c, "share": 33} for c in ("red", "green", "blue")])
    assert sum(d["share"] for d in details) == 100
    assert parse_color_details(["red", {"family": "blue", "share": 40}])[1]["share"] is None
    assert parse_color_details(
        [{"name": "maroon", "share": "60%"}, {"name": "wine", "share": 40}]
    ) == [{"hex": "#722f37", "name": "maroon", "family": "burgundy", "share": 100}]
    many = parse_color_details(
        [{"family": "red", "share": 100}]
        + [{"family": c, "share": 0.1} for c in ("blue", "green", "pink")]
    )
    assert sum(d["share"] for d in many) == 100 and min(d["share"] for d in many) >= 1


def test_details_follow_an_edited_colour_list():
    details = parse_color_details(GOOD["colors"])
    assert sync_color_details(details, ["navy", "white"]) == details
    edited = sync_color_details(details, ["red", "navy"])
    assert [d["family"] for d in edited] == ["red", "navy"]
    assert edited[1]["hex"] == "#1b2a4a"
    assert {d["share"] for d in edited} == {None}


async def _analyze(*answers, description="A shirt."):
    """Run analyze_image with scripted answers; returns the tags and the tag calls made."""
    calls, left = [], list(answers)

    async def call(_self, messages, task, *args, **kwargs):
        if task == "description":
            return description, None, None
        calls.append(messages)
        answer = left.pop(0)
        return (None, answer, None) if isinstance(answer, Exception) else (answer, None, None)

    with (
        patch.object(AIService, "_preprocess_image", return_value="x"),
        patch.object(AIService, "_call_with_fallback", call),
    ):
        return await AIService().analyze_image(
            "unused.jpg", locale="en", privacy_class=PrivacyClass.garment
        ), calls


async def test_a_good_answer_is_not_retried():
    tags, calls = await _analyze(json.dumps(GOOD))
    assert tags.type == "shirt" and len(calls) == 1


async def test_an_unreadable_answer_is_retried_once():
    tags, calls = await _analyze("I think it is a shirt", json.dumps(GOOD))
    assert tags.type == "shirt" and tags.garment.occasions == ["office", "date"]
    assert len(calls) == 2
    assert calls[1][-2] == {"role": "assistant", "content": "I think it is a shirt"}
    assert "ONLY the JSON" in calls[1][-1]["content"]


async def test_a_retry_fills_only_the_gaps():
    first = {**GOOD, "type": None, "pattern": "solid"}
    tags, _ = await _analyze(json.dumps(first), json.dumps(GOOD))
    assert (tags.type, tags.pattern) == ("shirt", "solid")


@pytest.mark.parametrize("second", ["still no json", RuntimeError("gone")])
async def test_partial_tags_survive_a_failed_retry(second):
    tags, calls = await _analyze(json.dumps({"pattern": "striped"}), second)
    assert (tags.type, tags.pattern, len(calls)) == ("unknown", "striped", 2)


async def test_nothing_usable_still_fails():
    with pytest.raises(AIUnusableResponseError):
        await _analyze("no", "no", description=None)


async def test_only_active_occasions_are_offered():
    service = AIService()
    service.tagging_occasions = ["office", "haldi"]
    prompt = service._tagging_prompt()
    assert "office, haldi\n" in prompt and "sangeet" not in prompt and "<<" not in prompt


def _occasion_rules():
    columns = OccasionRule.__table__.columns.keys()
    return [
        OccasionRule(**{k: v for k, v in row.items() if k in columns})
        for row in load_seed("occasions")
    ]


@pytest.mark.parametrize(
    "fields,kept",
    [
        ({"type": "jeans", "category": "bottom", "formality": "casual"}, ["daily"]),
        ({"type": "shirt", "category": "top", "formality": "smart-casual"}, ["daily", "office"]),
        ({"type": "shorts", "category": "bottom", "formality": "smart-casual"}, ["daily"]),
        ({"type": "leggings", "category": "activewear", "formality": "casual"}, ["daily", "gym"]),
        ({"type": "unknown"}, ["daily", "office", "gym"]),
    ],
)
def test_suggested_occasions_must_fit_their_own_rule(fields, kept):
    suggested = ["daily", "office", "gym", "moon"]
    assert fitting_occasions(ClothingItem(**fields), suggested, _occasion_rules()) == kept


def _apply(item, garment, allowed=True):
    policy = WashPolicy([WashRule(**row) for row in load_seed("wash_rules")], Decimal(1))
    apply_garment_tags(item, garment, policy, _occasion_rules(), may_set=lambda *_: allowed)
    return item


def test_incomplete_items_need_review():
    assert _apply(ClothingItem(type="unknown", colors=[]), GarmentTags()).needs_review is True
    done = ClothingItem(type="shirt", primary_color="navy", colors=["navy"], needs_review=True)
    assert _apply(done, GarmentTags()).needs_review is False


def test_care_guess_can_only_be_stricter_than_the_rule():
    blazer = ClothingItem(type="blazer", primary_color="navy", colors=["navy"])
    assert _apply(blazer, GarmentTags(care="machine")).effective_care == "dry_clean"
    shirt = ClothingItem(type="shirt", primary_color="navy", colors=["navy"])
    assert _apply(shirt, GarmentTags(care="hand")).effective_care == "hand"


def test_edited_fields_are_left_alone():
    item = ClothingItem(type="shirt", category="activewear", occasions=["gym"], colors=[])
    _apply(item, GarmentTags(category="top", occasions=["office"], care="hand"), allowed=False)
    assert (item.category, item.occasions, item.care) == ("activewear", ["gym"], None)


def test_category_comes_from_the_type_unless_the_photo_knows_better():
    assert resolve_category("kurta", "top") == "ethnic_top"
    assert resolve_category("t-shirt", "activewear") == "activewear"
    assert resolve_category("sneakers", "activewear") == "footwear"
    assert resolve_category("unknown", "top") == "top"
