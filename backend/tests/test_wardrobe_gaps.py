"""The gap report and reuse rules, with no database and no AI (spec §8 and §9)."""

import time
from datetime import date, timedelta
from types import SimpleNamespace
from urllib.parse import unquote

import pytest

from app.services.outfit_engine.context import DEFAULT_WEIGHTS
from app.services.wardrobe_gaps.coverage import Coverage
from app.services.wardrobe_gaps.gaps import family_for_hex, find_gaps, owns, virtual_item
from app.services.wardrobe_gaps.reuse import find_candidates
from app.services.wardrobe_gaps.shops import search_links, search_words
from app.utils.garment_vocabulary import COLORS, FORMALITY, ITEM_ROLE, PATTERNS, TYPES
from app.utils.wardrobe_vocabulary import load_seed
from tests.engine_helpers import COLOR_RULES, OCCASIONS, seed
from tests.test_outfit_engine import make

TODAY = date(2026, 12, 19)
ESSENTIALS = seed("essentials")
CATEGORIES = seed("palette_categories")


def stores(country: str) -> list[SimpleNamespace]:
    return [store for store in seed("stores") if store.country == country]


def coverage(items, occasions=None) -> Coverage:
    chosen = [OCCASIONS[key] for key in occasions or OCCASIONS]
    return Coverage(items, chosen, COLOR_RULES, min_harmony=0.45)


def gaps(items, best=(), avoid=(), **kwargs):
    return find_gaps(coverage(items, **kwargs), ESSENTIALS, CATEGORIES, best, avoid)


SHIRT, TROUSERS, SHOES = (("shirt", "white"), ("pants", "gray"), ("shoes", "brown"))


class TestCoverage:
    def test_an_empty_wardrobe_has_nothing(self):
        result = coverage([])
        assert set(result.outfits.values()) == {0}

    def test_one_item_makes_no_outfit(self):
        shirt = make(*SHIRT)
        result = coverage([shirt])
        assert result.outfits["daily"] == 0
        assert result.uses(shirt) == 0

    def test_outfits_count_without_shoes_and_say_so(self):
        result = coverage([make(*SHIRT), make(*TROUSERS)])
        assert result.outfits["office"] == 1
        assert not result.has_shoes["office"]
        assert coverage([make(*SHIRT), make(*TROUSERS), make(*SHOES)]).has_shoes["office"]

    def test_shoes_do_not_multiply_outfits(self):
        shoes = [make("shoes", color) for color in ("brown", "black", "white")]
        assert coverage([make(*SHIRT), make(*TROUSERS), *shoes]).outfits["office"] == 1

    def test_the_dress_code_is_strict(self):
        items = [make("t-shirt", "white", "casual"), make("jeans", "navy", "casual")]
        result = coverage(items)
        assert result.outfits["daily"] == 1
        assert result.outfits["office"] == 0

    def test_clashing_colours_do_not_count(self):
        assert coverage([make("shirt", "red"), make("pants", "pink")]).outfits["daily"] == 0

    def test_one_layer_or_jacket_but_not_a_waistcoat_on_bare_skin(self):
        items = [make(*SHIRT), make(*TROUSERS), make("vest", "gray"), make("blazer", "navy")]
        # plain, with the waistcoat, with the blazer
        assert coverage(items).outfits["office"] == 3

    def test_an_outfit_for_two_occasions_is_used_once(self):
        shirt = make(*SHIRT)
        result = coverage([shirt, make(*TROUSERS)])
        assert result.outfits["office"] == result.outfits["date"] == 1
        assert result.uses(shirt) == 1

    def test_a_set_is_an_outfit_by_itself(self):
        sherwani = make("sherwani", "burgundy", "very-formal")
        result = coverage([sherwani])
        assert result.outfits["wedding"] == 1
        assert result.uses(sherwani) == 1

    def test_shoes_are_used_by_the_outfits_of_their_occasions(self):
        dress_shoes = make("shoes", "black", "very-formal")
        mojari = make("mojari", "brown")
        items = [make(*SHIRT), make(*TROUSERS), make(*SHOES), dress_shoes, mojari]
        result = coverage(items, ["daily", "office"])
        assert result.uses(items[2]) == 1
        assert result.uses(dress_shoes) == 0
        # Mojari need ethnic clothes.
        assert result.uses(mojari) == 0


WARDROBE = [
    make(*SHIRT),
    make("shirt", "pink"),
    make("t-shirt", "red", "casual"),
    make(*TROUSERS),
    make("jeans", "navy", "casual"),
    make("sweater", "olive"),
    make("cardigan", "navy"),
    make("blazer", "navy"),
    make("suit", "navy", "formal"),
    make("kurta", "yellow"),
    make("churidar", "white"),
    make("nehru-jacket", "navy"),
    make("kurta-set", "cream"),
]


class TestUnlocks:
    @pytest.mark.parametrize(
        "new",
        [
            make("shirt", "light-blue"),
            make("pants", "beige"),
            make("sweater", "gray"),
            make("vest", "gray"),
            make("blazer", "gray"),
            make("suit", "gray", "formal"),
            make("sherwani", "burgundy", "very-formal"),
            make("kurta", "green"),
        ],
        ids=lambda item: item.type,
    )
    def test_the_shortcut_equals_a_full_recount(self, new):
        before, after = coverage(WARDROBE), coverage([*WARDROBE, new])
        unlocked = before.unlocks(new)
        assert unlocked.total == after.uses(new)
        assert unlocked.total > 0
        for key in OCCASIONS:
            difference = after.outfits[key] - before.outfits[key]
            assert difference >= 0
            assert unlocked.by_occasion.get(key, 0) == difference

    def test_shoes_complete_only_outfits_without_shoes(self):
        bare = [make(*SHIRT), make(*TROUSERS)]
        sneakers = make("sneakers", "white")
        assert coverage(bare).unlocks(sneakers).total == 1
        assert coverage([*bare, make(*SHOES)]).unlocks(sneakers).total == 0

    def test_both_items_must_be_in_the_outfit(self):
        shirt = make(*SHIRT)
        result = coverage([shirt, make("t-shirt", "white")])
        assert result.unlocks(make(*TROUSERS)).total == 2
        assert result.unlocks(make(*TROUSERS), with_item=shirt).total == 1
        assert result.unlocks(make("shirt", "pink"), with_item=shirt).total == 0


class TestGaps:
    def test_every_essential_is_missing_at_first_and_found_when_owned(self):
        assert {gap.key for gap in gaps([])} == {f"essential:{e.key}" for e in ESSENTIALS}
        for essential in ESSENTIALS:
            assert owns([virtual_item(essential)], essential), essential.key

    @pytest.mark.parametrize(
        ("key", "item", "expected"),
        [
            ("white-t-shirt", make("t-shirt", "white", "casual", pattern="graphic"), False),
            ("white-t-shirt", make("t-shirt", "white", "casual", pattern="solid"), True),
            ("beige-chinos", make("pants", "beige", subtype="Chinos"), True),
            ("beige-chinos", make("pants", "beige", subtype="joggers"), False),
            # A tag the AI could not read gets the benefit of the doubt.
            ("beige-chinos", make("pants", "beige"), True),
            ("black-shoes", make("shoes", "black", "casual"), False),
            ("wedding-set", make("kurta-set", "cream", "smart-casual"), False),
            ("wedding-set", make("kurta-set", "cream", "formal"), True),
            ("kurta-set", make("kurta-set", "red"), False),
        ],
    )
    def test_what_counts_as_owning_an_essential(self, key, item, expected):
        essential = next(e for e in ESSENTIALS if e.key == key)
        assert owns([item], essential) is expected

    def test_the_most_useful_purchase_comes_first(self):
        found = gaps([make("shirt", color) for color in ("white", "pink", "navy")])
        assert found[0].item.type in ("pants", "jeans")
        totals = [gap.outfits for gap in found if gap.outfits is not None]
        assert totals == sorted(totals, reverse=True)

    def test_accessories_have_no_number(self):
        belt = next(gap for gap in gaps(WARDROBE) if gap.key == "essential:brown-belt")
        assert belt.outfits is None
        assert belt.kind == "accessory"

    def test_palette_gaps_need_best_colours(self):
        assert not [gap for gap in gaps(WARDROBE) if gap.source == "palette"]

    def test_palette_gaps_skip_owned_senseless_and_repeated_colours(self):
        best = [
            {"name": "Deep navy", "hex": "#1c2b47"},
            {"name": "Fuchsia", "hex": "#c2207a"},
            {"name": "Olive", "hex": "#6b6b2f"},
            {"name": "Pure white", "hex": "#ffffff"},
        ]
        found = {gap.key for gap in gaps([make("pants", "olive")], best) if gap.source == "palette"}
        assert "palette:trousers:navy" in found
        assert "palette:shirts:olive" in found
        assert "palette:trousers:olive" not in found
        assert not {key for key in found if key.startswith("palette:trousers:p")}
        # The white shirt is a missing essential already.
        assert "palette:shirts:white" not in found

    def test_essentials_in_a_colour_to_avoid_are_marked(self):
        found = gaps([], avoid=[{"name": "Pure white", "hex": "#ffffff"}])
        marked = {gap.key for gap in found if gap.avoid_color}
        assert marked == {"essential:white-shirt", "essential:white-t-shirt"}

    def test_the_nearest_family_is_found(self):
        assert family_for_hex("#16244a") == "navy"
        assert family_for_hex("#141414") == "black"

    def test_a_big_wardrobe_takes_under_two_seconds(self):
        pieces = [
            *(("shirt", 35), ("t-shirt", 25), ("pants", 18), ("jeans", 12), ("sweater", 10)),
            *(("cardigan", 5), ("blazer", 6), ("jacket", 9), ("shoes", 12), ("kurta", 10)),
            *(("churidar", 4), ("kurta-set", 4)),
        ]
        colors = [c for c in COLORS if c not in ("gold", "silver")]
        items = [
            make(kind, colors[n % len(colors)]) for kind, count in pieces for n in range(count)
        ]
        assert len(items) == 150
        best = load_seed("color_palettes")[2]["best_colors"]
        start = time.perf_counter()
        assert gaps(items, best)
        assert time.perf_counter() - start < 2


def candidates(items, snoozed=(), avoid=(), **kwargs):
    result = coverage(items, **kwargs)
    return find_candidates(
        result,
        find_gaps(result, ESSENTIALS, CATEGORIES, (), ()),
        DEFAULT_WEIGHTS,
        TODAY,
        set(snoozed),
        avoid,
    )


class TestReuse:
    def test_an_idle_item_that_matches_nothing_is_a_candidate(self):
        (found,) = candidates([make("t-shirt", "red", "casual")])
        assert found.outfits == 0
        assert found.idle_days is None

    def test_an_item_in_two_outfits_is_not(self):
        shirt = make(*SHIRT)
        items = [shirt, make(*TROUSERS), make("pants", "navy")]
        assert shirt not in [c.item for c in candidates(items)]

    @pytest.mark.parametrize(("days", "expected"), [(119, 0), (120, 1)])
    def test_an_item_worn_lately_is_not(self, days, expected):
        item = make("t-shirt", "red", "casual", last_worn_at=TODAY - timedelta(days=days))
        assert len(candidates([item])) == expected

    def test_a_kept_item_is_not(self):
        item = make("t-shirt", "red", "casual")
        assert not candidates([item], snoozed=[item.id])

    def test_accessories_innerwear_and_unknown_types_never_are(self):
        assert not candidates([make("belt"), make("watch"), make("innerwear"), make("socks")])
        assert not candidates([make("unknown")])

    def test_nothing_is_flagged_when_every_occasion_is_switched_off(self):
        result = Coverage([make(*SHIRT)], [], COLOR_RULES, 0.45)
        assert not find_candidates(result, [], DEFAULT_WEIGHTS, TODAY, set(), ())

    def test_it_says_what_would_save_the_item(self):
        (found,) = candidates([make("shirt", "pink")])
        assert 1 <= len(found.rescue) <= 2
        assert {ITEM_ROLE[gap.item.type] for gap, _ in found.rescue} == {"bottom"}
        assert all(count > 0 for _, count in found.rescue)

    def test_colours_to_avoid_come_first(self):
        black, red = make("t-shirt", "black", "casual"), make("t-shirt", "red", "casual")
        found = candidates([red, black], avoid=[{"name": "Black", "hex": "#141414"}])
        assert [c.item for c in found] == [black, red]
        assert [c.avoid_color for c in found] == [True, False]


class TestShops:
    def test_german_words_in_germany_and_english_in_india(self):
        assert search_words("DE", "pants", "chinos", "beige") == "Herren Chino beige"
        assert search_words("IN", "pants", "chinos", "beige") == "beige chinos men"
        assert search_words("IN", "coat", None, None) == "coat men"

    def test_every_type_and_colour_has_words(self):
        for country in ("DE", "IN"):
            for kind in TYPES:
                assert search_words(country, kind, None, None)
            for color in COLORS:
                assert len(search_words(country, "shirt", None, color).split()) >= 3

    def test_links_go_to_stores_that_sell_the_item(self):
        names = {link.key for link in search_links(stores("IN"), make("kurta-set"), "cream")}
        assert "manyavar" in names
        assert "raymond" not in names
        assert {"zalando", "amazon-de"} <= {
            link.key for link in search_links(stores("DE"), make("shoes"), "brown")
        }

    def test_the_query_is_encoded(self):
        store = SimpleNamespace(
            key="x", name="X", country="DE", search_url="https://x.de/?q={query}&a=1",
            categories=["western"],
        )  # fmt: skip
        (link,) = search_links([store], make("shirt"), "white")
        assert link.url == "https://x.de/?q=Herren%20Hemd%20wei%C3%9F&a=1"
        assert unquote(link.url) == "https://x.de/?q=Herren Hemd weiß&a=1"


class TestSeeds:
    def test_essentials_and_categories_use_known_words(self):
        for row in [*ESSENTIALS, *CATEGORIES]:
            assert row.types and set(row.types) <= set(TYPES), row.key
            assert set(row.colors) <= set(COLORS), row.key
            assert row.formality in FORMALITY, row.key
        assert {e.pattern for e in ESSENTIALS} - {None} <= set(PATTERNS)

    def test_stores_match_the_spec(self):
        assert len(stores("DE")) == 8
        assert len(stores("IN")) == 13
        for row in seed("stores"):
            assert row.search_url.startswith("https://")
            assert row.search_url.count("{query}") == 1
            assert set(row.categories) <= {"western", "ethnic", "footwear"}
        assert len({row.key for row in seed("stores")}) == 21
