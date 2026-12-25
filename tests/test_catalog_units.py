import pytest
from pydantic import ValidationError

from app.guardrails.food import FoodRules
from app.models import Dish
from app.schemas.catalog import MenuFilters, SearchFilters
from app.services.catalog import matches_words, search_words
from app.services.delivery import distance_km, travel_minutes


def dish(veg_type="veg", jain=False, allergens=()) -> Dish:
    return Dish(veg_type=veg_type, jain_friendly=jain, allergens=list(allergens))


@pytest.mark.parametrize(
    ("diet", "allowed"),
    [
        ("veg", {"veg", "jain"}),
        ("jain", {"jain"}),
        ("eggetarian", {"veg", "jain", "egg"}),
        ("nonveg", {"veg", "jain", "egg", "nonveg"}),
    ],
)
def test_each_diet_allows_exactly_the_right_dishes(diet, allowed):
    dishes = {"veg": dish(), "jain": dish(jain=True), "egg": dish("egg"), "nonveg": dish("nonveg")}
    rules = FoodRules.of(diet, [])
    assert {name for name, item in dishes.items() if rules.allows(item)} == allowed


def test_an_unknown_diet_or_dish_type_is_refused_not_allowed():
    with pytest.raises(KeyError):
        FoodRules.of("vegan", [])
    assert not FoodRules.of("nonveg", []).allows(dish("mystery"))


def test_any_shared_allergen_is_a_conflict():
    rules = FoodRules.of("nonveg", ["peanut", "soy"])
    assert rules.conflicts(dish(allergens=["dairy", "soy"])) == ["contains_allergen"]
    assert rules.conflicts(dish(allergens=["dairy"])) == []


@pytest.mark.parametrize(
    ("profile_diet", "request_diet", "veg_type", "jain", "allowed"),
    [
        ("veg", "nonveg", "nonveg", False, False),  # a request cannot loosen the profile
        ("jain", "veg", "veg", False, False),
        ("nonveg", "veg", "nonveg", False, False),  # but it can tighten it
        ("nonveg", "jain", "veg", True, True),
        ("eggetarian", "jain", "egg", False, False),
    ],
)
def test_requests_only_tighten_the_profile(profile_diet, request_diet, veg_type, jain, allowed):
    rules = FoodRules.of(profile_diet, ["peanut"]).tightened(request_diet, ["soy"])
    assert rules.allows(dish(veg_type, jain)) is allowed
    assert not rules.allows(dish(jain=True, allergens=["peanut"]))
    assert not rules.allows(dish(jain=True, allergens=["soy"]))


def test_distance_matches_known_values():
    assert distance_km(0, 0, 0, 0) == 0
    # One degree of latitude on a sphere of radius 6371 km
    assert distance_km(12, 77, 13, 77) == pytest.approx(111.195, abs=0.001)
    assert distance_km(19.0760, 72.8777, 18.5204, 73.8567) == pytest.approx(120.2, abs=0.5)


@pytest.mark.parametrize(("km", "minutes"), [(0, 0), (0.01, 1), (1, 3), (5, 15), (5.01, 16)])
def test_travel_time_rounds_up_at_20_km_per_hour(km, minutes):
    assert travel_minutes(km, speed_kmh=20) == minutes


@pytest.mark.parametrize(
    ("query", "text", "expected"),
    [
        ("paneer biryani", "Paneer Biryani (Large)", True),
        ("Biryanis", "Veg Dum Biryani", True),
        ("biryani paneer", "Paneer Biryani", True),
        ("paneer biryani", "Paneer Tikka", False),
        ("egg", "Veggie Bowl", False),
        ("spice house 7", "Spice House 7", True),
        ("spice house 7", "Spice House 77", False),
        ("100% paneer_", "Paneer Tikka", False),
    ],
)
def test_word_matching(query, text, expected):
    assert matches_words(search_words(query), text) is expected


@pytest.mark.parametrize(
    "filters",
    [
        {"max_price": 0}, {"max_price": -1}, {"max_price": "cheap"}, {"min_rating": 5.1},
        {"min_rating": -0.1}, {"min_rating": "nan"}, {"max_eta": 0}, {"min_spice": 6},
        {"max_spice": -1}, {"min_spice": 4, "max_spice": 2}, {"diet": "vegan"},
        {"exclude_allergens": ["sesame"]}, {"limit": 0}, {"limit": 51}, {"offset": -1},
        {"query": "!!!"}, {"query": "a\x00b"}, {"query": "x" * 101}, {"sort": "name"},
        {"maxprice": 300},  # a misspelt filter must not be ignored silently
    ],
    ids=str,
)
@pytest.mark.parametrize("model", [SearchFilters, MenuFilters])
def test_invalid_filters_are_rejected(model, filters):
    with pytest.raises(ValidationError):
        model(**filters)


def test_blank_text_filters_mean_no_filter():
    filters = SearchFilters(query="  ", cuisine="")
    assert (filters.query, filters.cuisine) == (None, None)
