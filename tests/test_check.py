"""The fixed rules from docs/konzept.md, step 3. This is where the dangerous mistakes happen."""

from datetime import date
from itertools import product

import pytest
from pydantic import ValidationError

from minus_eins.check import DRIED_EMULSION_PAINT, Status, check, routes_for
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
) -> Recognition:
    return Recognition(
        item=item,
        category=category,
        condition=Condition.USED,
        has_battery=battery,
        confidence=confidence,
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


def test_dried_emulsion_paint_may_go_into_residual_waste():
    result = check(
        recognition(Category.PAINT_CHEMICAL, item="Eimer mit eingetrockneter Wandfarbe"),
        dispose(R.RESIDUAL_WASTE_BIN, waste_type=DRIED_EMULSION_PAINT),
        GUIDE,
    )
    assert result.status == Status.APPROVAL_POSSIBLE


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
        "dispersionsfarbe getrocknet",  # near miss of the real entry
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
    assert result.status == Status.REFERRAL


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
    """Real entry "Lacke, Lasur → Schadstoffsammlung", but the proposal says yellow bag."""
    result = check(
        recognition(Category.HOUSEHOLD), dispose(R.YELLOW_BAG, waste_type="Lacke, Lasur"), GUIDE
    )
    assert result.rule == "route_not_in_citation"


def test_approval_quotes_the_city_not_the_model():
    result = check(recognition(Category.HOUSEHOLD), dispose(R.RECYCLING_CENTER), GUIDE)
    assert result.reason == "Laut Abfall-ABC: Eintrag recycling_center → Wertstoffhof."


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


def test_every_result_has_a_reason():
    result = check(recognition(Category.BATTERY), dispose(R.RESIDUAL_WASTE_BIN), GUIDE)
    assert len(result.reason) > 10


# The whole input space instead of samples: every combination checked against the invariants.


def test_invariants_hold_for_every_combination():
    citations = [*(f"Eintrag {r.value}" for r in R), *EXTRA]
    checked = 0
    for category, battery, confidence, route, waste_type in product(
        Category, [False, True], [Confidence.HIGH, Confidence.MEDIUM], R, citations
    ):
        rec = recognition(category, battery, confidence)
        result = check(rec, dispose(route, waste_type), GUIDE)
        checked += 1
        if result.status != Status.APPROVAL_POSSIBLE:
            continue
        case = (category, battery, route, waste_type)
        assert route in routes_for(GUIDE[waste_type].disposal), case
        if rec.is_hazardous and route in HOUSEHOLD_BINS:
            assert case == (
                Category.PAINT_CHEMICAL,
                False,
                R.RESIDUAL_WASTE_BIN,
                DRIED_EMULSION_PAINT,
            ), case
        if category == Category.COOLING_HEATING_DEVICE:
            assert route in {R.SCRAP_METAL_COLLECTION, R.LANDFILL_BRANDHOLZ}, case
    assert checked == 12 * 2 * 2 * 13 * 17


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
