"""The outfit engine's rules, with no database and no AI (spec §5)."""

import time
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest

from app.models.item import ClothingItem
from app.services.outfit_engine.candidates import eligible_items
from app.services.outfit_engine.colors import ColorRules, delta_e, harmony, hex_to_lab
from app.services.outfit_engine.context import EngineContext, Occasion, core_key
from app.services.outfit_engine.rerank import parse_answer
from app.services.outfit_engine.score import Scorer, describe, headline
from app.services.outfit_engine.service import find_outfits, pick_varied
from app.services.weather_service import WeatherData
from tests.engine_helpers import COLOR_RULES, OCCASIONS

TODAY = date(2026, 12, 19)


def make(kind: str, color: str = "navy", formality: str | None = "smart-casual", **extra):
    return ClothingItem(
        id=uuid4(),
        type=kind,
        primary_color=color,
        colors=[color],
        formality=formality,
        season=[],
        style=[],
        occasions=[],
        wear_count=0,
        **extra,
    )


def weather(temperature: float = 18, **extra) -> WeatherData:
    values = {
        "feels_like": temperature,
        "humidity": 50,
        "precipitation_chance": 0,
        "precipitation_mm": 0,
        "wind_speed": 5,
        "condition": "cloudy",
        "condition_code": 3,
        "is_day": True,
        "uv_index": 1,
        "timestamp": datetime.now(UTC),
    }
    return WeatherData(temperature=temperature, **(values | extra))


def context(occasion: str = "office", temperature: float = 18, **extra) -> EngineContext:
    return EngineContext(
        occasion=OCCASIONS.get(occasion) or Occasion.from_vocabulary(occasion),
        weather=weather(temperature),
        target_date=TODAY,
        season="winter",
        colors=COLOR_RULES,
        **extra,
    )


def types(outfit) -> set[str]:
    return {item.type for item in outfit.items}


def basics(**extra) -> list[ClothingItem]:
    return [
        make("shirt", "white", **extra),
        make("pants", "gray", **extra),
        make("shoes", "brown", **extra),
    ]


class TestColours:
    def _harmony(self, *pieces):
        return harmony([make(kind, color) for kind, color in pieces], COLOR_RULES)

    def test_one_accent_beats_neutrals_beat_unrelated_beat_clashing(self):
        one = self._harmony(("shirt", "burgundy"), ("pants", "gray"))
        neutral = self._harmony(("shirt", "white"), ("pants", "gray"))
        unrelated = self._harmony(("shirt", "red"), ("pants", "olive"))
        clash = self._harmony(("shirt", "red"), ("pants", "pink"))
        assert one > neutral > unrelated > clash

    def test_all_black_is_flat(self):
        assert self._harmony(("shirt", "black"), ("pants", "black")) < self._harmony(
            ("shirt", "black"), ("pants", "gray")
        )

    def test_blue_jeans_count_as_neutral(self):
        assert self._harmony(("shirt", "red"), ("jeans", "blue")) == 1.0

    def test_two_patterns_are_penalised_but_texture_is_not(self):
        def score(pattern):
            return harmony(
                [make("shirt", "white", pattern="striped"), make("pants", "gray", pattern=pattern)],
                COLOR_RULES,
            )

        assert score("checkered") < score("textured") == score("solid")

    def test_lab_values_match_the_reference(self):
        assert hex_to_lab("#ffffff") == pytest.approx((100, 0, 0), abs=0.05)
        assert hex_to_lab("#ff0000") == pytest.approx((53.24, 80.09, 67.20), abs=0.05)

    def test_similar_colours_are_close(self):
        assert delta_e("#1b2a4a", "#1e2d4d") < 10 < delta_e("#1b2a4a", "#4a7db8")

    def test_a_missing_colour_does_not_crash(self):
        assert 0 <= harmony([ClothingItem(id=uuid4(), type="shirt")], ColorRules()) <= 1


class TestCandidates:
    def test_office_takes_no_shorts_activewear_or_ethnic_wear(self):
        items = [
            *basics(),
            make("shorts"),
            make("kurta"),
            make("t-shirt", category="activewear"),
        ]
        assert eligible_items(items, context()) == items[:3]

    def test_too_casual_is_out_while_something_fits(self):
        items = [*basics(), make("jeans", "blue", "casual")]
        assert items[3] not in eligible_items(items, context())

    def test_one_level_off_is_allowed_when_nothing_fits_and_scores_lower(self):
        shirt, pants, shoes = basics()
        casual = make("sneakers", "white", "casual")
        items = [shirt, pants, casual]
        assert casual in eligible_items(items, context())
        worse = find_outfits(items, context())[0][0]
        better = find_outfits([shirt, pants, make("sneakers", "white")], context())[0][0]
        assert worse.score < better.score
        assert casual not in eligible_items([shirt, pants, shoes, casual], context())

    def test_two_levels_off_never(self):
        assert eligible_items([make("shirt", formality="very-casual")], context()) == []

    def test_unknown_formality_and_the_users_own_tag_are_allowed(self):
        unknown, tagged = make("shirt", formality=None), make("pants", formality="casual")
        tagged.occasions = ["office"]
        assert eligible_items([unknown, tagged, make("jeans")], context())[:2] == [unknown, tagged]

    def test_shorts_are_out_in_the_cold_and_wool_sweaters_in_the_heat(self):
        shorts, sweater = make("shorts", formality="casual"), make("sweater", formality="casual")
        assert eligible_items([shorts], context("daily", 2)) == []
        assert eligible_items([sweater], context("daily", 33)) == []


class TestCombinations:
    def test_a_coat_in_the_cold_and_none_in_the_heat(self):
        items = [*basics(material="cotton"), make("coat", "navy", material="wool")]
        assert "coat" in types(find_outfits(items, context(temperature=2))[0][0])
        assert all("coat" not in types(o) for o in find_outfits(items, context(temperature=32))[0])

    def test_a_mild_day_needs_no_coat(self):
        items = [*basics(), make("coat", "navy", material="wool")]
        assert "coat" not in types(find_outfits(items, context(temperature=20))[0][0])

    def test_a_suit_needs_a_shirt(self):
        suit, shoes = make("suit", formality="formal"), make("shoes", "black", "formal")
        tee = make("t-shirt", "white", "formal")
        assert find_outfits([suit, shoes, tee], context("wedding"))[0] == []
        shirt = make("shirt", "light-blue", "formal")
        outfits, _ = find_outfits([suit, shoes, tee, shirt], context("wedding"))
        assert [types(o) for o in outfits] == [{"suit", "shoes", "shirt"}]

    def test_an_ethnic_set_is_worn_on_its_own(self):
        items = [
            make("sherwani", "gold", "very-formal"),
            make("mojari", "brown", "formal"),
            make("blazer", formality="formal"),
        ]
        outfits, _ = find_outfits(items, context("wedding", 20))
        assert [types(o) for o in outfits] == [{"sherwani", "mojari"}]

    def test_ethnic_pieces_are_not_mixed_at_random(self):
        items = [make(k) for k in ("shirt", "kurta", "churidar", "jeans", "mojari", "shoes")]
        found = [types(o) for o in find_outfits(items, context("puja"))[0]]
        assert {"kurta", "churidar", "mojari"} in found
        assert {"kurta", "jeans", "shoes"} in found
        assert not any({"shirt", "churidar"} <= outfit for outfit in found)
        assert not any({"shirt", "mojari"} <= outfit for outfit in found)

    def test_no_footwear_at_all_still_gives_outfits(self):
        assert types(find_outfits(basics()[:2], context())[0][0]) == {"shirt", "pants"}

    def test_no_bottom_gives_none(self):
        shirt, _, shoes = basics()
        assert find_outfits([shirt, shoes], context()) == ([], [])

    def test_a_chosen_item_is_in_every_outfit(self):
        other, blazer = make("shirt", "pink"), make("blazer")
        outfits, _ = find_outfits([*basics(), other, blazer], context(), [other, blazer])
        assert outfits
        assert all({other.id, blazer.id} <= {i.id for i in o.items} for o in outfits)


class TestRepeatRules:
    @pytest.mark.parametrize(("days", "allowed"), [(1, False), (6, False), (7, True), (-1, False)])
    def test_an_office_top_rests_for_seven_days(self, days, allowed):
        items = basics()
        worn = {items[0].id: {TODAY - timedelta(days=days)}}
        outfits, limits = find_outfits(items, context(item_days=worn))
        assert bool(outfits) is allowed
        assert limits == ([] if allowed else ["top_repeat"])

    def test_the_top_rule_is_only_for_the_office(self):
        items = basics()
        worn = {items[0].id: {TODAY - timedelta(days=1)}}
        assert find_outfits(items, context("date", item_days=worn))[0]

    @pytest.mark.parametrize(("days", "allowed"), [(1, False), (13, False), (14, True)])
    def test_the_same_outfit_rests_for_fourteen_days(self, days, allowed):
        items = basics()
        worn = {core_key(items): {TODAY - timedelta(days=days)}}
        outfits, limits = find_outfits(items, context("date", outfit_days=worn))
        assert bool(outfits) is allowed
        assert limits == ([] if allowed else ["outfit_repeat"])

    def test_a_rejected_combination_never_returns_for_any_occasion(self):
        items = [*basics(), make("shirt", "pink")]
        rejected = {core_key(items[:3])}
        for occasion in ("office", "date", "party"):
            outfits, limits = find_outfits(items, context(occasion, rejected=rejected))
            assert [o.items[0] for o in outfits] == [items[3]]
            assert limits == ["rejected"]

    def test_a_belt_does_not_make_a_new_combination(self):
        items = basics()
        assert core_key([*items, make("belt"), make("watch")]) == core_key(items)

    def test_a_rejected_item_ranks_lower(self):
        items = [*basics(), make("shirt", "white")]
        outfits, _ = find_outfits(items, context(item_rejections={items[0].id: 1}))
        assert outfits[0].items[0] is items[3]

    def test_shown_outfits_wait_unless_nothing_else_is_left(self):
        items = [*basics(), make("shirt", "pink")]
        shown = {core_key(items[:3])}
        outfits, limits = find_outfits(items, context(shown=shown))
        assert [o.items[0] for o in outfits] == [items[3]]
        assert limits == ["shown"]
        assert find_outfits(items[:3], context(shown=shown))[0]


class TestScoring:
    def test_haldi_prefers_yellow(self):
        yellow, grey = make("kurta", "yellow"), make("kurta", "gray")
        items = [grey, yellow, make("churidar", "white"), make("mojari", "brown")]
        assert yellow in find_outfits(items, context("haldi", 25))[0][0].items

    def test_a_wedding_avoids_all_black(self):
        black, navy = make("suit", "black", "formal"), make("suit", "navy", "formal")
        items = [
            black,
            navy,
            make("shirt", "light-blue", "formal"),
            make("shoes", "brown", "formal"),
        ]
        assert navy in find_outfits(items, context("wedding"))[0][0].items

    def test_a_forgotten_shirt_comes_before_a_recent_one(self):
        recent, forgotten = make("shirt", "white"), make("shirt", "white")
        recent.last_worn_at = TODAY - timedelta(days=8)
        forgotten.last_worn_at = TODAY - timedelta(days=90)
        items = [recent, forgotten, *basics()[1:]]
        best = find_outfits(items, context("date"))[0][0]
        assert forgotten in best.items
        reasons = Scorer(context("date"), items).explain(best)
        assert "You haven't worn the white shirt for 90 days." in reasons

    def test_unknown_parts_do_not_lower_the_score(self):
        best = find_outfits(basics(), context())[0][0]
        assert "palette" not in best.parts
        assert "body" not in best.parts
        assert best.score > 0.5

    def test_three_options_have_three_tops(self):
        shirts = [make("shirt", c) for c in ("white", "light-blue", "pink", "burgundy")]
        items = [*shirts, make("pants", "gray"), make("pants", "navy"), *basics()[2:]]
        picked = pick_varied(find_outfits(items, context())[0], 3)
        assert len({o.items[0].id for o in picked}) == 3

    def test_one_shirt_still_gives_different_options(self):
        items = [*basics(), make("pants", "navy"), make("pants", "beige")]
        picked = pick_varied(find_outfits(items, context())[0], 3)
        assert len({core_key(o.items) for o in picked}) == 3

    def test_descriptions(self):
        chinos = make("pants", "navy", subtype="chinos")
        shirt = make("shirt", "light-blue")
        assert describe(chinos) == "navy chinos"
        assert headline((shirt, chinos)) == "Light blue shirt with navy chinos"

    def test_three_hundred_items_take_under_a_second(self):
        kinds = ("shirt", "sweater", "pants", "shoes", "blazer", "coat", "t-shirt", "hoodie")
        colors = ("navy", "white", "burgundy", "olive", "gray", "pink", "blue")
        items = [make(kinds[n % 8], colors[n % 7]) for n in range(300)]
        started = time.perf_counter()
        assert find_outfits(items, context(temperature=8))[0]
        assert time.perf_counter() - started < 1


class TestAnswerParsing:
    def test_text_around_the_json_is_ignored(self):
        content = 'Sure!\n```json\n{"ranking": [{"option": 2, "why": "Calm\\n colours."}]}\n```'
        assert parse_answer(content, 3) == {1: "Calm colours."}

    @pytest.mark.parametrize(
        "content",
        [
            "",
            "no json",
            "{broken",
            "[]",
            "{}",
            '{"ranking": []}',
            '{"ranking": "best"}',
            '{"ranking": [{"option": 9, "why": "x"}]}',
            '{"ranking": [{"option": 1}]}',
        ],
    )
    def test_rubbish_is_refused(self, content):
        assert parse_answer(content, 3) is None


def test_headline_names_the_top_first_in_any_order():
    items = (make("pants", "gray"), make("blazer", "navy"), make("shirt", "white"))
    assert headline(items) == "White shirt with gray trousers"
