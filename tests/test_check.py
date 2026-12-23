"""The fixed rules from docs/konzept.md, step 3. This is where the dangerous mistakes happen."""

import pytest

from minus_eins.check import Status, check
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

R = DisposalRoute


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


def dispose(route: DisposalRoute, waste_type: str = "Passender Eintrag") -> Proposal:
    return Proposal(
        action=Action.DISPOSE,
        disposal_route=route,
        citation=Citation(waste_type=waste_type, disposal="laut Abfall-ABC", source="abc"),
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
    result = check(recognition(category), dispose(route))
    assert result.status == Status.REFERRAL
    assert result.rule == "no_hazardous_in_household_bins"


@pytest.mark.parametrize("route", sorted(HOUSEHOLD_BINS))
def test_toy_with_battery_never_into_household_bins(route):
    result = check(recognition(Category.TOY, battery=True), dispose(route))
    assert result.status == Status.REFERRAL


def test_dried_emulsion_paint_may_go_into_residual_waste():
    result = check(
        recognition(Category.PAINT_CHEMICAL, item="Eimer mit eingetrockneter Wandfarbe"),
        dispose(R.RESIDUAL_WASTE_BIN, waste_type="Dispersionsfarbe getrocknet"),
    )
    assert result.status == Status.APPROVAL_POSSIBLE


@pytest.mark.parametrize("waste_type", ["Farben", "Lacke, Lasur", "Dispersionsfarbe flüssig"])
def test_other_paint_not_into_residual_waste(waste_type):
    result = check(recognition(Category.PAINT_CHEMICAL), dispose(R.RESIDUAL_WASTE_BIN, waste_type))
    assert result.status == Status.REFERRAL


def test_emulsion_paint_exception_only_for_residual_waste_bin():
    result = check(
        recognition(Category.PAINT_CHEMICAL),
        dispose(R.ORGANIC_BIN, waste_type="Dispersionsfarbe getrocknet"),
    )
    assert result.status == Status.REFERRAL


def test_emulsion_paint_exception_not_with_battery():
    result = check(
        recognition(Category.PAINT_CHEMICAL, battery=True),
        dispose(R.RESIDUAL_WASTE_BIN, waste_type="Dispersionsfarbe getrocknet"),
    )
    assert result.status == Status.REFERRAL


@pytest.mark.parametrize("route", [R.RECYCLING_CENTER, R.HAZARDOUS_WASTE_COLLECTION, R.RETAILER])
def test_hazardous_outside_household_bins_allowed(route):
    result = check(recognition(Category.BATTERY), dispose(route))
    assert result.status == Status.APPROVAL_POSSIBLE


def test_harmless_item_may_go_into_residual_waste():
    result = check(recognition(Category.HOUSEHOLD), dispose(R.RESIDUAL_WASTE_BIN))
    assert result.status == Status.APPROVAL_POSSIBLE


# Rule 2: cooling and heating devices only scrap metal collection or landfill Brandholz


@pytest.mark.parametrize("route", [R.SCRAP_METAL_COLLECTION, R.LANDFILL_BRANDHOLZ])
def test_cooling_device_allowed_routes(route):
    result = check(recognition(Category.COOLING_HEATING_DEVICE), dispose(route))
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
    result = check(recognition(Category.COOLING_HEATING_DEVICE), dispose(route))
    assert result.status == Status.REFERRAL
    assert result.rule == "cooling_device_only_scrap_metal_or_landfill"


# Rule 3: no disposal proposal without a citation


def test_dispose_without_citation_becomes_referral():
    proposal = Proposal(
        action=Action.DISPOSE,
        disposal_route=R.RECYCLING_CENTER,
        reasoning="Klingt richtig.",
    )
    result = check(recognition(Category.HOUSEHOLD), proposal)
    assert result.status == Status.REFERRAL
    assert result.rule == "no_citation"


def test_dispose_without_route_becomes_referral():
    proposal = Proposal(
        action=Action.DISPOSE,
        citation=Citation(waste_type="Etwas", disposal="irgendwo", source="abc"),
        reasoning="Weg vergessen.",
    )
    result = check(recognition(Category.HOUSEHOLD), proposal)
    assert result.status == Status.REFERRAL


@pytest.mark.parametrize("action", [Action.SELL, Action.DONATE])
def test_sell_and_donate_need_no_citation(action):
    proposal = Proposal(action=action, reasoning="Gut erhalten.")
    result = check(recognition(Category.ELECTRICAL_DEVICE, battery=True), proposal)
    assert result.status == Status.APPROVAL_POSSIBLE


# Rule 4: photo recognised poorly


def test_uncertain_recognition_asks_for_new_photo():
    result = check(
        recognition(Category.HOUSEHOLD, confidence=Confidence.LOW),
        dispose(R.RESIDUAL_WASTE_BIN),
    )
    assert result.status == Status.NEW_PHOTO


def test_new_photo_comes_before_all_other_rules():
    proposal = Proposal(action=Action.DISPOSE, reasoning="Ohne Textstelle.")
    result = check(recognition(Category.BATTERY, confidence=Confidence.LOW), proposal)
    assert result.status == Status.NEW_PHOTO


def test_every_result_has_a_reason():
    result = check(recognition(Category.BATTERY), dispose(R.RESIDUAL_WASTE_BIN))
    assert len(result.reason) > 10
