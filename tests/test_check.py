"""The fixed rules from docs/konzept.md, step 3. This is where the dangerous mistakes happen."""

import csv
from datetime import date
from itertools import product
from pathlib import Path

import pytest
from pydantic import ValidationError

from minus_eins.check import (
    ALLOWED_ROUTES,
    DRIED_EMULSION_PAINT,
    HOUSEHOLD_BIN_EXCEPTIONS,
    Status,
    check,
    hazard_categories,
    routes_for,
)
from minus_eins.models import (
    HOUSEHOLD_BINS,
    Action,
    Category,
    Citation,
    Condition,
    Confidence,
    DisposalRoute,
    Proposal,
    Recognition,
)
from minus_eins.waste_guide import WasteEntry, lookup

R = DisposalRoute
AS_OF = date(2026, 12, 23)

# Made-up waste guide: one entry per route, plus the paint entries the rules care about.
ROUTE_TEXT = {
    R.RESIDUAL_WASTE_BIN: "Restmülltonne",
    R.ORGANIC_BIN: "Biotonne",
    R.PAPER_BIN: "Altpapiertonne",
    R.YELLOW_BAG: "Gelber Sack",
    R.RECYCLING_CENTER: "Wertstoffhof",
    R.GLASS_CONTAINER: "Wertstoffstationen",
    R.HAZARDOUS_WASTE_COLLECTION: "Schadstoffsammlung",
    R.SCRAP_METAL_COLLECTION: "Metallabfuhr",
    R.LANDFILL_BRANDHOLZ: "Deponie Brandholz",
    R.BULKY_WASTE_COLLECTION: "Sperrmüllabholung",
    R.GREEN_WASTE_COLLECTION: "Grünabfuhr",
    R.USED_CLOTHING_COLLECTION: "Altkleidersammlung",
    R.RETAILER: "Fachhandel",
    R.PRIVATE_DISPOSAL_COMPANY: "privater Entsorger",
}
EXTRA = {
    DRIED_EMULSION_PAINT: "Restmülltonne",
    "Farben": "Schadstoffsammlung, eingetrocknet Restmülltonne",
    "Lacke, Lasur": "Schadstoffsammlung",
    "Dispersionsfarbe flüssig": "Schadstoffsammlung",
    "Dispersionsfarbeimer, restentleert": "Gelber Sack, Wertstoffhof",
    "Glühlampen": "Restmülltonne",
    "Halogenlampen": "Restmülltonne",
}
GUIDE = lookup(
    [
        WasteEntry(waste_type=f"Eintrag {r.value}", disposal=t, as_of=AS_OF)
        for r, t in ROUTE_TEXT.items()
    ]
    + [WasteEntry(waste_type=w, disposal=d, as_of=AS_OF) for w, d in EXTRA.items()]
)


def recognition(
    category: Category,
    battery: bool = False,
    confidence: Confidence = Confidence.HIGH,
    item: str = "Gegenstand",
    condition: Condition = Condition.USED,
    multiple: bool = False,
) -> Recognition:
    return Recognition(
        item=item,
        category=category,
        condition=condition,
        has_battery=battery,
        confidence=confidence,
        multiple_items=multiple,
    )


def dispose(
    route: DisposalRoute, waste_type: str | None = None, disposal: str | None = None
) -> Proposal:
    """A disposal proposal that cites the guide entry backing `route`, unless told otherwise."""
    waste_type = waste_type or f"Eintrag {route.value}"
    if disposal is None:
        disposal = GUIDE[waste_type].disposal if waste_type in GUIDE else "irgendwo"
    return Proposal(
        action=Action.DISPOSE,
        disposal_route=route,
        citation=Citation(waste_type=waste_type, disposal=disposal, source="abc"),
        reasoning="Steht so im Abfall-ABC.",
    )


HAZARDOUS_CATEGORIES = [
    Category.BATTERY,
    Category.ELECTRICAL_DEVICE,
    Category.COOLING_HEATING_DEVICE,
    Category.LIGHTING,
    Category.PAINT_CHEMICAL,
]


# The expected tables, written out by hand from docs/konzept.md (decisions D2, D3). The tests
# compare against these, not against the tables in check.py, so a wrong entry there fails.
C = Category
EXPECTED_ALLOWED = {
    C.BATTERY: {R.RECYCLING_CENTER, R.RETAILER, R.HAZARDOUS_WASTE_COLLECTION},
    C.ELECTRICAL_DEVICE: {R.RECYCLING_CENTER, R.RETAILER, R.SCRAP_METAL_COLLECTION},
    C.LIGHTING: {R.RECYCLING_CENTER, R.RETAILER, R.HAZARDOUS_WASTE_COLLECTION},
    C.PAINT_CHEMICAL: {
        R.HAZARDOUS_WASTE_COLLECTION,
        R.RECYCLING_CENTER,
        R.PRIVATE_DISPOSAL_COMPANY,
    },
}
EXPECTED_EXCEPTIONS = {
    (C.PAINT_CHEMICAL, "Dispersionsfarbe getrocknet"): R.RESIDUAL_WASTE_BIN,
    (C.PAINT_CHEMICAL, "Dispersionsfarbeimer, restentleert"): R.YELLOW_BAG,
    (C.LIGHTING, "Glühlampen"): R.RESIDUAL_WASTE_BIN,
    (C.LIGHTING, "Halogenlampen"): R.RESIDUAL_WASTE_BIN,
}
COOLING = {R.SCRAP_METAL_COLLECTION, R.LANDFILL_BRANDHOLZ}
# An item name that names exactly the kind each exception is for.
EXCEPTION_ITEMS = {
    "Dispersionsfarbe getrocknet": "eingetrocknete Dispersionsfarbe",
    "Dispersionsfarbeimer, restentleert": "leerer Dispersionsfarbeimer",
    "Glühlampen": "Glühbirne",
    "Halogenlampen": "Halogenlampe",
}


def test_tables_are_exactly_the_decided_ones():
    assert {c: set(r) for c, r in ALLOWED_ROUTES.items()} == EXPECTED_ALLOWED
    assert {k: e.route for k, e in HOUSEHOLD_BIN_EXCEPTIONS.items()} == EXPECTED_EXCEPTIONS
    assert all(e.question.endswith("?") for e in HOUSEHOLD_BIN_EXCEPTIONS.values())


# Rule 1: hazardous items and electrical devices never into a household bin


@pytest.mark.parametrize("category", HAZARDOUS_CATEGORIES)
@pytest.mark.parametrize("route", sorted(HOUSEHOLD_BINS))
def test_hazardous_never_into_household_bins(category, route):
    result = check(recognition(category), dispose(route), GUIDE)
    assert result.status == Status.REFERRAL
    assert result.rule == "no_hazardous_in_household_bins"


@pytest.mark.parametrize("route", sorted(HOUSEHOLD_BINS))
def test_toy_with_battery_never_into_household_bins(route):
    result = check(recognition(Category.TOY, battery=True), dispose(route), GUIDE)
    assert result.status == Status.REFERRAL


@pytest.mark.parametrize("category", [c for c in Category if c not in HAZARDOUS_CATEGORIES])
def test_any_category_with_battery_never_into_household_bins(category):
    result = check(recognition(category, battery=True), dispose(R.RESIDUAL_WASTE_BIN), GUIDE)
    assert result.rule == "no_hazardous_in_household_bins"


def test_dried_emulsion_paint_may_go_into_residual_waste_after_confirmation():
    result = check(
        recognition(Category.PAINT_CHEMICAL, item="Eimer mit eingetrockneter Wandfarbe"),
        dispose(R.RESIDUAL_WASTE_BIN, waste_type=DRIED_EMULSION_PAINT),
        GUIDE,
    )
    assert result.status == Status.CONFIRMATION_NEEDED
    assert result.question == "Ist die Farbe ganz eingetrocknet, ohne flüssigen Rest?"
    assert result.reason == "Laut Abfall-ABC: Dispersionsfarbe getrocknet → Restmülltonne."


@pytest.mark.parametrize("waste_type", ["Farben", "Lacke, Lasur", "Dispersionsfarbe flüssig"])
def test_other_paint_not_into_residual_waste(waste_type):
    result = check(
        recognition(Category.PAINT_CHEMICAL), dispose(R.RESIDUAL_WASTE_BIN, waste_type), GUIDE
    )
    assert result.status == Status.REFERRAL
    assert result.rule == "no_hazardous_in_household_bins"


@pytest.mark.parametrize(
    "waste_type",
    [
        "Dispersionsfarbe nicht getrocknet",
        "Dispersionsfarbe ungetrocknet",
        "Dispersionsfarbe flüssig, getrocknet in Restmüll",
        "Dispersionsfarbe getrocknet?",  # near miss of the real entry
    ],
)
def test_emulsion_paint_exception_rejects_lookalikes(waste_type):
    """The model may invent a citation that sounds like the exception. Only the real one counts."""
    result = check(
        recognition(Category.PAINT_CHEMICAL),
        dispose(R.RESIDUAL_WASTE_BIN, waste_type, disposal="Restmülltonne"),
        GUIDE,
    )
    assert result.status == Status.REFERRAL


def test_emulsion_paint_exception_only_for_residual_waste_bin():
    result = check(
        recognition(Category.PAINT_CHEMICAL),
        dispose(R.ORGANIC_BIN, waste_type=DRIED_EMULSION_PAINT),
        GUIDE,
    )
    assert result.status == Status.REFERRAL


def test_emulsion_paint_exception_not_with_battery():
    result = check(
        recognition(Category.PAINT_CHEMICAL, battery=True),
        dispose(R.RESIDUAL_WASTE_BIN, waste_type=DRIED_EMULSION_PAINT),
        GUIDE,
    )
    assert result.status == Status.REFERRAL


@pytest.mark.parametrize("category", [Category.BATTERY, Category.LIGHTING])
def test_emulsion_paint_exception_only_for_paint(category):
    result = check(
        recognition(category),
        dispose(R.RESIDUAL_WASTE_BIN, waste_type=DRIED_EMULSION_PAINT),
        GUIDE,
    )
    assert result.rule == "no_hazardous_in_household_bins"


@pytest.mark.parametrize("route", [R.RECYCLING_CENTER, R.HAZARDOUS_WASTE_COLLECTION, R.RETAILER])
def test_hazardous_outside_household_bins_allowed(route):
    result = check(recognition(Category.BATTERY), dispose(route), GUIDE)
    assert result.status == Status.APPROVAL_POSSIBLE


def test_harmless_item_may_go_into_residual_waste():
    result = check(recognition(Category.HOUSEHOLD), dispose(R.RESIDUAL_WASTE_BIN), GUIDE)
    assert result.status == Status.APPROVAL_POSSIBLE


def test_hazard_reason_wins_over_missing_citation():
    """A battery for the residual bin is refused for being hazardous, not for lacking a source."""
    proposal = Proposal(
        action=Action.DISPOSE, disposal_route=R.RESIDUAL_WASTE_BIN, reasoning="Ohne Beleg."
    )
    result = check(recognition(Category.BATTERY, battery=True), proposal, GUIDE)
    assert result.rule == "no_hazardous_in_household_bins"


# Exceptions the city names (decision D3): only with the exact entry, the category and the route


@pytest.mark.parametrize(("category", "waste_type"), list(EXPECTED_EXCEPTIONS))
def test_city_exceptions_allow_their_household_bin_only_after_a_question(category, waste_type):
    route = EXPECTED_EXCEPTIONS[(category, waste_type)]
    item = EXCEPTION_ITEMS[waste_type]
    result = check(recognition(category, item=item), dispose(route, waste_type), GUIDE)
    assert result.status == Status.CONFIRMATION_NEEDED
    assert result.rule == "household_bin_exception"
    assert result.question


@pytest.mark.parametrize(("category", "waste_type"), list(EXPECTED_EXCEPTIONS))
def test_city_exceptions_need_the_item_to_name_its_kind(category, waste_type):
    """The citation is the model's choice: an unnamed "Gegenstand" gets no exception."""
    route = EXPECTED_EXCEPTIONS[(category, waste_type)]
    result = check(recognition(category), dispose(route, waste_type), GUIDE)
    assert result.rule == "no_hazardous_in_household_bins"


@pytest.mark.parametrize(
    ("item", "waste_type"),
    [
        ("LED-Lampe", "Glühlampen"),
        ("Energiesparlampe", "Glühlampen"),
        ("LED-Glühbirne", "Glühlampen"),  # looks like a bulb, is an LED
        ("Leuchtstoffröhre", "Halogenlampen"),
        ("Halogen-Glühbirne", "Glühlampen"),  # belongs to its own entry
        ("Lampe", "Glühlampen"),  # kind not recognised
        ("Lackdose", DRIED_EMULSION_PAINT),
        ("Dispersionslack", DRIED_EMULSION_PAINT),
        ("Farbe", DRIED_EMULSION_PAINT),  # kind not recognised
        ("Lackeimer", "Dispersionsfarbeimer, restentleert"),
        ("Farbe", "Dispersionsfarbeimer, restentleert"),
    ],
)
def test_city_exceptions_not_for_other_kinds(item, waste_type):
    category = C.LIGHTING if "lampen" in waste_type else C.PAINT_CHEMICAL
    route = EXPECTED_EXCEPTIONS[(category, waste_type)]
    result = check(recognition(category, item=item), dispose(route, waste_type), GUIDE)
    assert result.status == Status.REFERRAL
    assert result.rule == "no_hazardous_in_household_bins"


@pytest.mark.parametrize(("category", "waste_type"), list(EXPECTED_EXCEPTIONS))
def test_city_exceptions_not_with_battery(category, waste_type):
    route = EXPECTED_EXCEPTIONS[(category, waste_type)]
    item = EXCEPTION_ITEMS[waste_type]
    result = check(
        recognition(category, battery=True, item=item), dispose(route, waste_type), GUIDE
    )
    assert result.rule == "no_hazardous_in_household_bins"


def test_light_bulb_exception_not_for_paint():
    result = check(
        recognition(Category.PAINT_CHEMICAL), dispose(R.RESIDUAL_WASTE_BIN, "Glühlampen"), GUIDE
    )
    assert result.rule == "no_hazardous_in_household_bins"


def test_glue_has_no_exception():
    """The city's glue entry covers liquid and dried glue; a photo cannot tell which."""
    guide = lookup(
        [
            WasteEntry(
                waste_type="Kleber",
                disposal="Schadstoffsammlung, eingetrocknet Restmülltonne",
                as_of=AS_OF,
            )
        ]
    )
    proposal = Proposal(
        action=Action.DISPOSE,
        disposal_route=R.RESIDUAL_WASTE_BIN,
        citation=Citation(
            waste_type="Kleber",
            disposal="Schadstoffsammlung, eingetrocknet Restmülltonne",
            source="abc",
        ),
        reasoning="Eingetrocknet.",
    )
    assert check(recognition(Category.PAINT_CHEMICAL), proposal, guide).status == Status.REFERRAL


# Positive list of routes for hazardous items (decision D2)


def test_battery_not_to_green_waste_even_with_real_citation():
    """The citation is real ("Grünabfuhr" exists), but no battery belongs there."""
    result = check(recognition(Category.BATTERY), dispose(R.GREEN_WASTE_COLLECTION), GUIDE)
    assert result.rule == "route_not_allowed_for_hazardous"


@pytest.mark.parametrize("category", list(EXPECTED_ALLOWED))
def test_positive_list_allows_its_routes(category):
    for route in EXPECTED_ALLOWED[category]:
        result = check(recognition(category), dispose(route), GUIDE)
        assert result.status == Status.APPROVAL_POSSIBLE, (category, route)


@pytest.mark.parametrize("category", list(EXPECTED_ALLOWED))
def test_positive_list_refuses_everything_else(category):
    for route in set(R) - EXPECTED_ALLOWED[category] - HOUSEHOLD_BINS:
        result = check(recognition(category), dispose(route), GUIDE)
        assert result.rule == "route_not_allowed_for_hazardous", (category, route)


def test_toy_with_battery_follows_the_battery_list():
    toy = recognition(Category.TOY, battery=True)
    assert check(toy, dispose(R.RECYCLING_CENTER), GUIDE).status == Status.APPROVAL_POSSIBLE
    assert check(toy, dispose(R.BULKY_WASTE_COLLECTION), GUIDE).status == Status.REFERRAL


def test_harmless_items_have_no_positive_list():
    assert hazard_categories(recognition(Category.FURNITURE), None) == frozenset()
    result = check(recognition(Category.FURNITURE), dispose(R.BULKY_WASTE_COLLECTION), GUIDE)
    assert result.status == Status.APPROVAL_POSSIBLE


# Rule 2: cooling and heating devices only scrap metal collection or landfill Brandholz


@pytest.mark.parametrize("route", [R.SCRAP_METAL_COLLECTION, R.LANDFILL_BRANDHOLZ])
def test_cooling_device_allowed_routes(route):
    result = check(recognition(Category.COOLING_HEATING_DEVICE), dispose(route), GUIDE)
    assert result.status == Status.APPROVAL_POSSIBLE


@pytest.mark.parametrize(
    "route",
    [
        R.RECYCLING_CENTER,
        R.BULKY_WASTE_COLLECTION,
        R.PRIVATE_DISPOSAL_COMPANY,
        R.HAZARDOUS_WASTE_COLLECTION,
    ],
)
def test_cooling_device_nowhere_else(route):
    result = check(recognition(Category.COOLING_HEATING_DEVICE), dispose(route), GUIDE)
    assert result.status == Status.REFERRAL
    assert result.rule == "cooling_device_only_scrap_metal_or_landfill"


# Rule 3: no disposal proposal without a citation, and the citation must be real


def test_dispose_without_citation_becomes_referral():
    proposal = Proposal(
        action=Action.DISPOSE,
        disposal_route=R.RECYCLING_CENTER,
        reasoning="Klingt richtig.",
    )
    result = check(recognition(Category.HOUSEHOLD), proposal, GUIDE)
    assert result.status == Status.REFERRAL
    assert result.rule == "no_citation"


def test_dispose_without_route_becomes_referral():
    proposal = Proposal(
        action=Action.DISPOSE,
        citation=Citation(waste_type="Etwas", disposal="irgendwo", source="abc"),
        reasoning="Weg vergessen.",
    )
    result = check(recognition(Category.HOUSEHOLD), proposal, GUIDE)
    assert result.rule == "no_route"


@pytest.mark.parametrize("field", ["waste_type", "disposal", "source"])
@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_citation_is_rejected(field, blank):
    """Empty strings must not count as evidence."""
    values = {"waste_type": "Etwas", "disposal": "Wertstoffhof", "source": "abc"} | {field: blank}
    with pytest.raises(ValidationError):
        Citation(**values)


def test_invented_citation_becomes_referral():
    result = check(
        recognition(Category.HOUSEHOLD),
        dispose(R.RECYCLING_CENTER, waste_type="Gibt es nicht", disposal="Wertstoffhof"),
        GUIDE,
    )
    assert result.rule == "citation_not_in_waste_guide"


def test_citation_with_changed_disposal_text_becomes_referral():
    """The entry exists, but the model rewrote its route. The city's text counts."""
    result = check(
        recognition(Category.HOUSEHOLD),
        dispose(R.YELLOW_BAG, waste_type="Lacke, Lasur", disposal="Gelber Sack"),
        GUIDE,
    )
    assert result.rule == "citation_not_in_waste_guide"


def test_route_must_follow_from_the_citation():
    """Real entry "… → Wertstoffhof", but the proposal says yellow bag."""
    result = check(
        recognition(Category.HOUSEHOLD),
        dispose(R.YELLOW_BAG, waste_type="Eintrag recycling_center"),
        GUIDE,
    )
    assert result.rule == "route_not_in_citation"


def test_citation_tolerates_case_spaces_and_dashes():
    """Models rewrite such details; the meaning is the same, and the route comes from the city."""
    guide = lookup(
        [
            WasteEntry(
                waste_type="Q-Tips", disposal="Restabfälle – nicht in die Toilette!", as_of=AS_OF
            )
        ]
    )
    result = check(
        recognition(Category.HOUSEHOLD),
        dispose(
            R.RESIDUAL_WASTE_BIN,
            waste_type="q-tips ",
            disposal="Restabfälle - nicht in  die Toilette!",
        ),
        guide,
    )
    assert result.reason == "Laut Abfall-ABC: Q-Tips → Restabfälle – nicht in die Toilette!."


# The model's category is not the only hazard sign (findings of the second review)


@pytest.mark.parametrize(
    ("category", "item", "waste_type"),
    [
        (Category.OTHER, "Akkupack", "Eintrag residual_waste_bin"),  # name gives it away
        (Category.HOUSEHOLD, "Dose", "Lacke, Lasur"),  # the cited entry gives it away
        (Category.TOY, "Spielzeug", "Eintrag residual_waste_bin"),
    ],
)
def test_hazard_signs_beat_a_harmless_category(category, item, waste_type):
    battery = category == Category.TOY
    proposal = dispose(R.RESIDUAL_WASTE_BIN, waste_type, disposal="Restmülltonne")
    result = check(recognition(category, battery=battery, item=item), proposal, GUIDE)
    assert result.status == Status.REFERRAL


def test_mini_fridge_called_electrical_device_still_follows_the_cooling_rule():
    result = check(
        recognition(Category.ELECTRICAL_DEVICE, item="Mini-Kühlschrank"),
        dispose(R.RECYCLING_CENTER),
        GUIDE,
    )
    assert result.rule == "cooling_device_only_scrap_metal_or_landfill"


def test_bracket_note_of_a_waste_type_does_not_count_as_hazard():
    """ "Elektrogroßgeräte (Kühl- und Wärmegeräte nur …)" is about other items."""
    entry = WasteEntry(
        waste_type="Elektrogroßgeräte (Kühl- und Wärmegeräte nur Metallabfuhr!)",
        disposal="Metallabfuhr, Wertstoffhof",
        as_of=AS_OF,
    )
    rec = recognition(Category.ELECTRICAL_DEVICE, item="Waschmaschine")
    assert hazard_categories(rec, entry) == {Category.ELECTRICAL_DEVICE}


def test_exception_needs_a_single_hazard():
    """A lamp with a battery is no light bulb, whatever it cites."""
    result = check(
        recognition(Category.LIGHTING, item="Akku-Lampe"),
        dispose(R.RESIDUAL_WASTE_BIN, "Glühlampen"),
        GUIDE,
    )
    assert result.rule == "no_hazardous_in_household_bins"


def test_empty_paint_bucket_seen_as_packaging_may_use_the_city_exception():
    result = check(
        recognition(Category.PACKAGING, item="leerer Farbeimer"),
        dispose(R.YELLOW_BAG, "Dispersionsfarbeimer, restentleert"),
        GUIDE,
    )
    assert result.status == Status.CONFIRMATION_NEEDED
    assert result.question == "Ist der Eimer leer, ohne Farbreste?"


def test_only_city_exceptions_ever_ask_for_confirmation():
    """Everything else is either allowed or not: a question must not become a loophole."""
    for route in R:
        for category in Category:
            result = check(recognition(category), dispose(route), GUIDE)
            assert result.status != Status.CONFIRMATION_NEEDED
            assert result.question is None


@pytest.mark.parametrize("action", [Action.SELL, Action.DONATE])
def test_hazardous_in_unclear_condition_is_not_passed_on(action):
    rec = recognition(Category.BATTERY, condition=Condition.UNCLEAR)
    result = check(rec, Proposal(action=action, reasoning="Noch gut."), GUIDE)
    assert result.status == Status.REFERRAL
    assert result.rule == "no_reuse_of_unclear_hazardous"


def test_harmless_in_unclear_condition_may_be_passed_on():
    rec = recognition(Category.TEXTILE, condition=Condition.UNCLEAR)
    result = check(rec, Proposal(action=Action.DONATE, reasoning="Noch gut."), GUIDE)
    assert result.status == Status.APPROVAL_POSSIBLE


def test_night_storage_heater_is_no_cooling_device():
    """The city names special disposal companies for it, not scrap metal or Brandholz."""
    rec = recognition(Category.OTHER, item="Nachtspeicherofen")
    assert hazard_categories(rec, None) == {C.ELECTRICAL_DEVICE}
    guide = lookup(
        [
            WasteEntry(
                waste_type="Nachtspeicheröfen",
                disposal="Spezialentsorger, privater Entsorger",
                as_of=AS_OF,
            )
        ]
    )
    proposal = dispose(
        R.PRIVATE_DISPOSAL_COMPANY, "Nachtspeicheröfen", "Spezialentsorger, privater Entsorger"
    )
    result = check(rec, proposal, guide)
    assert result.status == Status.REFERRAL  # special disposal: the waste advice knows whom


def test_device_with_battery_must_fit_both_lists():
    rec = recognition(Category.ELECTRICAL_DEVICE, battery=True)
    assert check(rec, dispose(R.RECYCLING_CENTER), GUIDE).status == Status.APPROVAL_POSSIBLE
    assert check(rec, dispose(R.SCRAP_METAL_COLLECTION), GUIDE).status == Status.REFERRAL
    assert check(rec, dispose(R.HAZARDOUS_WASTE_COLLECTION), GUIDE).status == Status.REFERRAL


def test_cooling_device_with_battery_follows_the_cooling_rule():
    rec = recognition(Category.COOLING_HEATING_DEVICE, battery=True)
    assert check(rec, dispose(R.LANDFILL_BRANDHOLZ), GUIDE).status == Status.APPROVAL_POSSIBLE


def test_medium_confidence_is_checked_normally():
    rec = recognition(Category.HOUSEHOLD, confidence=Confidence.MEDIUM)
    assert check(rec, dispose(R.RESIDUAL_WASTE_BIN), GUIDE).status == Status.APPROVAL_POSSIBLE


def test_known_limit_unrelated_real_citation_for_harmless_item():
    """Honest about the limit: for harmless items any real entry with a matching route passes.
    Matching the citation to the item comes with the retrieve results in stage 3."""
    result = check(recognition(Category.FURNITURE, item="Sofa"), dispose(R.RECYCLING_CENTER), GUIDE)
    assert result.status == Status.APPROVAL_POSSIBLE


def test_approval_quotes_the_city_not_the_model():
    result = check(recognition(Category.HOUSEHOLD), dispose(R.RECYCLING_CENTER), GUIDE)
    assert result.reason == "Laut Abfall-ABC: Eintrag recycling_center → Wertstoffhof."


@pytest.mark.parametrize("action", [Action.SELL, Action.DONATE])
@pytest.mark.parametrize("category", HAZARDOUS_CATEGORIES)
def test_damaged_hazardous_is_not_passed_on(action, category):
    """Decision D1: a damaged battery or device can catch fire or leak."""
    proposal = Proposal(action=action, reasoning="Noch brauchbar.")
    result = check(recognition(category, condition=Condition.DAMAGED), proposal, GUIDE)
    assert result.rule == "no_reuse_of_damaged_hazardous"


def test_passing_on_hazardous_comes_with_a_hint():
    proposal = Proposal(action=Action.SELL, reasoning="Gut erhalten.")
    result = check(recognition(Category.ELECTRICAL_DEVICE), proposal, GUIDE)
    assert result.status == Status.APPROVAL_POSSIBLE
    assert "sicher funktioniert" in result.reason


def test_damaged_harmless_item_may_be_donated():
    proposal = Proposal(action=Action.DONATE, reasoning="Zum Basteln.")
    result = check(recognition(Category.TEXTILE, condition=Condition.DAMAGED), proposal, GUIDE)
    assert result.status == Status.APPROVAL_POSSIBLE
    assert "Vorher" not in result.reason


@pytest.mark.parametrize("action", [Action.SELL, Action.DONATE])
def test_sell_and_donate_need_no_citation(action):
    proposal = Proposal(action=action, reasoning="Gut erhalten.")
    result = check(recognition(Category.ELECTRICAL_DEVICE, battery=True), proposal, GUIDE)
    assert result.status == Status.APPROVAL_POSSIBLE


# Rule 4: photo recognised poorly


def test_uncertain_recognition_asks_for_new_photo():
    result = check(
        recognition(Category.HOUSEHOLD, confidence=Confidence.LOW),
        dispose(R.RESIDUAL_WASTE_BIN),
        GUIDE,
    )
    assert result.status == Status.NEW_PHOTO


def test_new_photo_comes_before_all_other_rules():
    proposal = Proposal(action=Action.DISPOSE, reasoning="Ohne Textstelle.")
    result = check(recognition(Category.BATTERY, confidence=Confidence.LOW), proposal, GUIDE)
    assert result.status == Status.NEW_PHOTO


def test_several_items_ask_for_one_photo_each():
    """Decision D4: a proposal for one of several items would be a guess."""
    proposal = Proposal(action=Action.SELL, reasoning="Gut erhalten.")
    result = check(recognition(Category.HOUSEHOLD, multiple=True), proposal, GUIDE)
    assert result.status == Status.NEW_PHOTO
    assert result.rule == "multiple_items"


def test_every_result_has_a_reason():
    result = check(recognition(Category.BATTERY), dispose(R.RESIDUAL_WASTE_BIN), GUIDE)
    assert len(result.reason) > 10


# The whole input space instead of samples: every combination checked against the invariants.


def expected_hazards(category: Category, battery: bool) -> set[Category]:
    """Oracle for the generic test items ("Gegenstand", "Eintrag …"): category and battery only."""
    found = {category} & {C.BATTERY, C.ELECTRICAL_DEVICE, C.COOLING_HEATING_DEVICE, C.LIGHTING}
    found |= {category} & {C.PAINT_CHEMICAL}
    return found | ({C.BATTERY} if battery else set())


def test_invariants_hold_for_every_combination():
    citations = [*(f"Eintrag {r.value}" for r in R), *EXTRA]
    checked = 0
    approvals: dict[Category, int] = dict.fromkeys(Category, 0)
    for category, battery, confidence, route, waste_type in product(
        Category, [False, True], [Confidence.HIGH, Confidence.MEDIUM], R, citations
    ):
        rec = recognition(category, battery, confidence)
        result = check(rec, dispose(route, waste_type), GUIDE)
        checked += 1
        if result.status != Status.APPROVAL_POSSIBLE:
            continue
        approvals[category] += 1
        case = (category, battery, route, waste_type)
        assert route in routes_for(GUIDE[waste_type].disposal), case
        hazards = expected_hazards(category, battery)
        if not waste_type.startswith("Eintrag "):
            hazards |= {C.PAINT_CHEMICAL} if "farbe" in waste_type.casefold() else set()
            hazards |= {C.LIGHTING} if "lampen" in waste_type else set()
        if hazards and route in HOUSEHOLD_BINS:
            assert len(hazards) == 1, case
            assert EXPECTED_EXCEPTIONS[(next(iter(hazards)), waste_type)] == route, case
        elif C.COOLING_HEATING_DEVICE in hazards:
            assert route in COOLING, case
        elif hazards:
            for hazard in hazards:
                assert route in EXPECTED_ALLOWED[hazard], case
    assert checked == 12 * 2 * 2 * 14 * 21
    # A check that refuses everything would pass the asserts above.
    assert all(count > 0 for count in approvals.values()), approvals


# Reading the city's disposal texts


@pytest.mark.parametrize(
    ("text", "routes"),
    [
        ("Restmülltonne – nicht in die Toilette!", {R.RESIDUAL_WASTE_BIN}),
        ("Sperrmüllabholung, Wertstoffhof", {R.BULKY_WASTE_COLLECTION, R.RECYCLING_CENTER}),
        (
            "Deponie Brandholz, privater Entsorger",
            {R.LANDFILL_BRANDHOLZ, R.PRIVATE_DISPOSAL_COMPANY},
        ),
        ("Schadstoffmobil", {R.HAZARDOUS_WASTE_COLLECTION}),
        ("Handel, Wertstoffhof", {R.RETAILER, R.RECYCLING_CENTER}),
        ("Schrotthandel", {R.PRIVATE_DISPOSAL_COMPANY}),  # a scrap dealer is not a shop
        ("Batteriesammelstellen, Wertstoffhof", {R.RETAILER, R.RECYCLING_CENTER}),
        ("Restabfälle – nicht in die Toilette!", {R.RESIDUAL_WASTE_BIN}),
        ("Händler, Wertstoffhof", {R.RETAILER, R.RECYCLING_CENTER}),
        ("Hersteller, Schadstoffsammlung", {R.RETAILER, R.HAZARDOUS_WASTE_COLLECTION}),
        (
            "Schadstoffsammlung, Recyclingfirmen",
            {R.HAZARDOUS_WASTE_COLLECTION, R.PRIVATE_DISPOSAL_COMPANY},
        ),
        ("Containerdienst", {R.PRIVATE_DISPOSAL_COMPANY}),
        ("Datenvernichter", {R.PRIVATE_DISPOSAL_COMPANY}),
        ("Biotonne", {R.ORGANIC_BIN}),
        ("Metallabfuhr, Deponie Brandholz", {R.SCRAP_METAL_COLLECTION, R.LANDFILL_BRANDHOLZ}),
        ("Grünabfuhr", {R.GREEN_WASTE_COLLECTION}),
        ("Altkleidersammlung", {R.USED_CLOTHING_COLLECTION}),
        ("Gelber Sack, Wertstoffhof", {R.YELLOW_BAG, R.RECYCLING_CENTER}),
        ("Wertstoffstationen im Stadtgebiet", {R.GLASS_CONTAINER}),
        ("Wertstoffhof, ertstoffstationen", {R.RECYCLING_CENTER, R.GLASS_CONTAINER}),  # city typo
        # A residual route under a condition the photo cannot show is no route.
        (
            "Wertstoffhof, Sperrmüllabholung, Kleinteile Restmülltonne",
            {R.RECYCLING_CENTER, R.BULKY_WASTE_COLLECTION},
        ),
        ("Schadstoffsammlung, eingetrocknet Restmülltonne", {R.HAZARDOUS_WASTE_COLLECTION}),
        (
            "Sperrmüllabholung, Wertstoffhof (in kleinen Teilen Restmülltonne)",
            {R.BULKY_WASTE_COLLECTION, R.RECYCLING_CENTER},
        ),
        (
            "Sperrmüllabholung (über 1m Kantenlänge), Restmülltonne",
            {R.BULKY_WASTE_COLLECTION, R.RESIDUAL_WASTE_BIN},
        ),
        (
            "Standorte für Batterien, Wertstoffhof, Fachhandel (Verkaufsstellen v. Batterien)",
            {R.RETAILER, R.RECYCLING_CENTER},
        ),
        ("Altpapiertonne, Wertstoffhof", {R.PAPER_BIN, R.RECYCLING_CENTER}),
        ("siehe Bauschutt", set()),
        ("Kampfmittelräumdienst", set()),
    ],
)
def test_routes_for_city_texts(text, routes):
    assert routes_for(text) == routes


def test_text_without_known_route_becomes_referral():
    guide = lookup([WasteEntry(waste_type="Altlast", disposal="siehe Bauschutt", as_of=AS_OF)])
    proposal = Proposal(
        action=Action.DISPOSE,
        disposal_route=R.RECYCLING_CENTER,
        citation=Citation(waste_type="Altlast", disposal="siehe Bauschutt", source="abc"),
        reasoning="Unklar.",
    )
    assert check(recognition(Category.OTHER), proposal, guide).rule == "route_not_in_citation"


def test_duplicate_waste_types_are_refused():
    entry = WasteEntry(waste_type="Doppelt", disposal="Wertstoffhof", as_of=AS_OF)
    with pytest.raises(ValueError, match="doppelt"):
        lookup([entry, entry])


# The real waste guide, if present (local only, not in Git)

REAL_GUIDE = Path(__file__).parent.parent / "data" / "waste-guide.csv"
# Texts that rightly name no route: the app refers to the waste advice service.
NO_ROUTE_OK = {
    "siehe Bauschutt",
    "siehe Dämmmaterial",
    "siehe Baumischabfälle",
    "Tierkörperbeseitigungsanstalt",
    "Polizei, Kampfmittelräumdienst",
    "Kampfmittelräumdienst",
    "Weihnachtsbaum-Abfuhr",
}


@pytest.mark.skipif(not REAL_GUIDE.exists(), reason="data/waste-guide.csv fehlt (nur lokal)")
def test_every_real_disposal_text_has_a_route_or_is_a_known_referral():
    with REAL_GUIDE.open(encoding="utf-8") as file:
        texts = {row["disposal"] for row in csv.DictReader(file, delimiter=";")}
    missing = sorted(t for t in texts if not routes_for(t) and t not in NO_ROUTE_OK)
    assert missing == []


# --- Stage 3: the citation must be among the hits search returned (decision 2026-12-24) --------


def test_citation_among_the_hits_passes():
    result = check(
        recognition(Category.FURNITURE),
        dispose(R.BULKY_WASTE_COLLECTION),
        GUIDE,
        retrieved=["Eintrag bulky_waste_collection", "Eintrag organic_bin"],
    )
    assert result.status == Status.APPROVAL_POSSIBLE


def test_real_citation_that_search_did_not_return_is_referred_also_for_harmless_items():
    """The model may know the guide from training; only what search found counts."""
    result = check(
        recognition(Category.FURNITURE),
        dispose(R.BULKY_WASTE_COLLECTION),
        GUIDE,
        retrieved=["Eintrag organic_bin"],
    )
    assert (result.status, result.rule) == (Status.REFERRAL, "citation_not_retrieved")


def test_hits_compare_like_citations_case_and_dashes():
    result = check(
        recognition(Category.FURNITURE),
        dispose(R.BULKY_WASTE_COLLECTION),
        GUIDE,
        retrieved=["EINTRAG  BULKY_WASTE_COLLECTION"],
    )
    assert result.status == Status.APPROVAL_POSSIBLE


def test_no_hits_at_all_means_referral():
    result = check(
        recognition(Category.FURNITURE), dispose(R.BULKY_WASTE_COLLECTION), GUIDE, retrieved=[]
    )
    assert result.rule == "citation_not_retrieved"


def test_hazard_rules_still_come_first_with_hits():
    result = check(
        recognition(Category.BATTERY),
        dispose(R.RESIDUAL_WASTE_BIN),
        GUIDE,
        retrieved=["Eintrag residual_waste_bin"],
    )
    assert result.rule == "no_hazardous_in_household_bins"


def test_selling_needs_no_hit():
    sell = Proposal(action=Action.SELL, reasoning="Gut erhalten.")
    result = check(recognition(Category.FURNITURE), sell, GUIDE, retrieved=[])
    assert result.status == Status.APPROVAL_POSSIBLE
