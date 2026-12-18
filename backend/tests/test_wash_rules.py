"""FORK: wash limits, climate rounding and status transitions (spec §7), without a database."""

from decimal import Decimal

import pytest

from app.models.item import ClothingItem
from app.models.wardrobe import WashRule
from app.services.wash_rules import WashPolicy, climate_limit
from app.utils.wardrobe_vocabulary import load_seed

TEMPERATE, HOT_HUMID = Decimal("1.00"), Decimal("0.60")


def policy(multiplier=TEMPERATE, extra=()):
    return WashPolicy([*(WashRule(**row) for row in load_seed("wash_rules")), *extra], multiplier)


def item(type_="shirt", wears=0, **fields):
    values = {"sent_to_laundry": False, "wardrobe_status": "clean", "needs_wash": False, **fields}
    return ClothingItem(type=type_, wears_since_wash=wears, **values)


def status(item_, policy_=None):
    (policy_ or policy()).apply(item_)
    return item_.wardrobe_status


@pytest.mark.parametrize(
    ("limit", "expected"), [(0, 0), (1, 1), (2, 1), (3, 2), (4, 2), (5, 3), (10, 6)]
)
def test_hot_humid_rounding(limit, expected):
    assert climate_limit(limit, HOT_HUMID) == expected
    assert climate_limit(limit, TEMPERATE) == limit


def test_half_rounds_up():
    assert climate_limit(5, Decimal("0.5")) == 3


def test_a_shirt_goes_clean_worn_laundry():
    shirts = [status(item(wears=n)) for n in range(5)]
    assert shirts == ["clean", "worn", "worn", "laundry", "laundry"]


def test_needs_wash_follows_the_status():
    shirt = item(wears=3)
    policy().apply(shirt)
    assert (shirt.wash_limit, shirt.effective_care, shirt.needs_wash) == (3, "machine", True)
    shirt.wears_since_wash = 2
    policy().apply(shirt)
    assert (shirt.wardrobe_status, shirt.needs_wash) == ("worn", False)


def test_dry_clean_items_go_to_dry_clean():
    assert status(item("blazer", 9)) == "worn"
    assert status(item("blazer", 10)) == "dry_clean"
    assert status(item("sherwani", 1)) == "dry_clean"
    assert status(item("shirt", 3, care="dry_clean")) == "dry_clean"
    assert status(item("blazer", 10, care="machine")) == "laundry"


def test_limit_zero_is_never_automatic():
    for type_ in ("jacket", "coat", "sneakers", "belt"):
        for multiplier in (TEMPERATE, HOT_HUMID):
            assert status(item(type_, 50), policy(multiplier)) == "worn"
    assert status(item("shirt", 50, wash_interval=0)) == "worn"


def test_sent_by_hand():
    assert status(item("jacket", 0, sent_to_laundry=True)) == "laundry"
    assert status(item("coat", 2, sent_to_laundry=True)) == "dry_clean"


def test_own_limit_ignores_the_climate():
    shirt = item(wears=3, wash_interval=4)
    assert status(shirt, policy(HOT_HUMID)) == "worn"
    assert shirt.wash_limit == 4


def test_switching_region_there_and_back_leaves_nothing_stuck():
    shirt = item(wears=2)
    assert status(shirt, policy(TEMPERATE)) == "worn"
    assert status(shirt, policy(HOT_HUMID)) == "laundry"
    assert status(shirt, policy(TEMPERATE)) == "worn"
    assert shirt.needs_wash is False


def test_rule_order_category_then_subtype_then_type_then_default():
    chinos = WashRule(type="pants", subtype="chinos", wear_limit=7, care="hand")
    rules = policy(extra=[chinos])
    assert rules.evaluate("t-shirt", None, "activewear").limit == 1
    assert rules.evaluate("pants", "Chinos", "bottom") == (7, "hand")
    assert rules.evaluate("pants", "cargo", "bottom").limit == 4
    assert rules.evaluate("unknown", None, None) == (3, "machine")


@pytest.mark.parametrize("state", ["retired", "reuse_candidate", "reused"])
def test_lifecycle_states_are_not_overwritten(state):
    shirt = item(wears=9, wardrobe_status=state)
    assert status(shirt) == state
    assert shirt.needs_wash is True


def test_missing_counters_count_as_zero():
    fresh = ClothingItem(type="shirt")
    assert status(fresh) == "clean"
