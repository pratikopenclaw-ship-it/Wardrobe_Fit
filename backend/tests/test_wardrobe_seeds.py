"""FORK: the seed files say exactly what docs/SPEC.md §4 and §7 say."""

import pytest

from app.utils.garment_vocabulary import COLORS, OCCASIONS, TYPES
from app.utils.wardrobe_vocabulary import CARE, CATEGORIES, TYPE_CATEGORY, load_seed

OCCASION_ROWS = {row["key"]: row for row in load_seed("occasions")}
RULES = {row["type"] or row["category"]: row for row in load_seed("wash_rules")}


def test_occasions_match_the_spec():
    top = [k for k, row in OCCASION_ROWS.items() if row["parent"] is None]
    special = [k for k, row in OCCASION_ROWS.items() if row["parent"] == "special_function"]
    assert top == ["daily", "office", "party", "date", "gym"]
    assert special == ["wedding", "sangeet", "haldi", "mehendi", "engagement", "puja"]


def test_occasion_values_exist_in_the_vocabularies():
    for key, row in OCCASION_ROWS.items():
        assert key in OCCASIONS
        assert 1 <= row["formality_min"] <= row["formality_max"] <= 5
        assert set(row["allowed_categories"]) <= set(CATEGORIES)
        assert set(row["preferred_categories"]) <= set(row["allowed_categories"])
        assert set(row["excluded_types"]) <= set(TYPES)
        assert set(row["preferred_color_families"] + row["avoid_color_families"]) <= set(COLORS)


def test_colour_and_category_rules():
    assert OCCASION_ROWS["haldi"]["preferred_color_families"] == ["yellow", "white", "cream"]
    assert "green" in OCCASION_ROWS["mehendi"]["preferred_color_families"]
    assert OCCASION_ROWS["wedding"]["avoid_color_families"] == ["black", "white"]
    assert "activewear" not in OCCASION_ROWS["office"]["allowed_categories"]
    assert "shorts" in OCCASION_ROWS["office"]["excluded_types"]
    for key in ("haldi", "mehendi", "puja"):
        assert "ethnic_top" in OCCASION_ROWS[key]["preferred_categories"]


@pytest.mark.parametrize(
    ("target", "limit", "care"),
    [
        ("innerwear", 1, "machine"),
        ("socks", 1, "machine"),
        ("activewear", 1, "machine"),
        ("t-shirt", 3, "machine"),
        ("shirt", 3, "machine"),
        ("polo", 3, "machine"),
        ("kurta", 2, "machine"),
        ("pants", 4, "machine"),
        ("jeans", 5, "machine"),
        ("sweater", 5, "machine"),
        ("blazer", 10, "dry_clean"),
        ("suit", 10, "dry_clean"),
        ("sherwani", 1, "dry_clean"),
        ("kurta-set", 1, "dry_clean"),
        ("jacket", 0, "machine"),
        ("coat", 0, "dry_clean"),
    ],
)
def test_wash_limits_match_the_spec(target, limit, care):
    assert (RULES[target]["wear_limit"], RULES[target]["care"]) == (limit, care)


def test_every_type_has_a_category_and_a_rule():
    assert set(TYPE_CATEGORY) == set(TYPES) == set(RULES) - {"activewear"}
    assert {row["care"] for row in RULES.values()} <= set(CARE)


def test_shoes_and_accessories_are_never_automatic():
    for type_, category in TYPE_CATEGORY.items():
        if category in ("footwear", "accessory"):
            assert RULES[type_]["wear_limit"] == 0, type_
