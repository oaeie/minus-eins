"""Step 3: fixed rules that every proposal of the agent must pass.

These rules live in code on purpose, not in the prompt: they always apply the same way, no matter
what the model writes or what a photo says. When in doubt, referral to the city's waste advice
service wins. Source of the rules: docs/konzept.md, section "Feste Regeln".

The model's citation is never trusted as such: it is looked up in the real waste guide, and the
proposed route must follow from the city's text. The reasons are shown to the user and therefore
stay in German.
"""

import re
from collections.abc import Mapping
from enum import StrEnum

from pydantic import BaseModel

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
from minus_eins.waste_guide import WasteEntry

R = DisposalRoute

COOLING_DEVICE_ROUTES = frozenset({R.SCRAP_METAL_COLLECTION, R.LANDFILL_BRANDHOLZ})

# Where hazardous items may go at all (positive list). A real citation is not enough: the model
# could cite an unrelated entry, e.g. "Laub → Grünabfuhr" for a battery. Cooling and heating
# devices have their own rule below.
ALLOWED_ROUTES: dict[Category, frozenset[DisposalRoute]] = {
    Category.BATTERY: frozenset({R.RECYCLING_CENTER, R.RETAILER, R.HAZARDOUS_WASTE_COLLECTION}),
    Category.ELECTRICAL_DEVICE: frozenset(
        {R.RECYCLING_CENTER, R.RETAILER, R.SCRAP_METAL_COLLECTION}
    ),
    Category.LIGHTING: frozenset({R.RECYCLING_CENTER, R.RETAILER, R.HAZARDOUS_WASTE_COLLECTION}),
    Category.PAINT_CHEMICAL: frozenset(
        {R.HAZARDOUS_WASTE_COLLECTION, R.RECYCLING_CENTER, R.PRIVATE_DISPOSAL_COMPANY}
    ),
}

# The household-bin exceptions the city's waste guide names. Matched exactly against the city's
# entry, never against model text: "Dispersionsfarbe nicht getrocknet" must not qualify.
# Not here on purpose: "Kleber" (one entry for liquid and dried glue; a photo cannot tell).
DRIED_EMULSION_PAINT = "Dispersionsfarbe getrocknet"
HOUSEHOLD_BIN_EXCEPTIONS: dict[tuple[Category, str], DisposalRoute] = {
    (Category.PAINT_CHEMICAL, DRIED_EMULSION_PAINT): R.RESIDUAL_WASTE_BIN,
    (Category.PAINT_CHEMICAL, "Dispersionsfarbeimer, restentleert"): R.YELLOW_BAG,
    (Category.LIGHTING, "Glühlampen"): R.RESIDUAL_WASTE_BIN,
    (Category.LIGHTING, "Halogenlampen"): R.RESIDUAL_WASTE_BIN,
}


def allowed_routes(recognition: Recognition) -> frozenset[DisposalRoute] | None:
    """The positive list for this item, or None if it is not hazardous (or a cooling device)."""
    routes = ALLOWED_ROUTES.get(recognition.category)
    if recognition.has_battery and recognition.category != Category.COOLING_HEATING_DEVICE:
        battery = ALLOWED_ROUTES[Category.BATTERY] | ALLOWED_ROUTES[Category.ELECTRICAL_DEVICE]
        routes = battery if routes is None else routes | battery
    return routes


# Which words in the city's disposal text name which route. Text without a known word yields no
# route, and the proposal becomes a referral: unknown means ask, not guess.
_ROUTE_WORDS: list[tuple[str, DisposalRoute]] = [
    (r"restmüll|restabfälle", DisposalRoute.RESIDUAL_WASTE_BIN),
    (r"biotonne", DisposalRoute.ORGANIC_BIN),
    (r"altpapier", DisposalRoute.PAPER_BIN),
    (r"gelber sack", DisposalRoute.YELLOW_BAG),
    (r"wertstoffhof", DisposalRoute.RECYCLING_CENTER),
    (r"schadstoff", DisposalRoute.HAZARDOUS_WASTE_COLLECTION),
    (r"metallabfuhr", DisposalRoute.SCRAP_METAL_COLLECTION),
    (r"brandholz", DisposalRoute.LANDFILL_BRANDHOLZ),
    (r"sperrmüll", DisposalRoute.BULKY_WASTE_COLLECTION),
    (r"grünabfuhr", DisposalRoute.GREEN_WASTE_COLLECTION),
    (r"altkleider", DisposalRoute.USED_CLOTHING_COLLECTION),
    # Battery collection points are by law in the shops that sell batteries.
    (
        r"\bfachhandel|\bhandel\b|händler|hersteller|batteriesammel|standorte für batterien",
        DisposalRoute.RETAILER,
    ),
    (
        r"entsorger|recyclingfirm|containerdienst|schrotthandel|datenvernichter",
        DisposalRoute.PRIVATE_DISPOSAL_COMPANY,
    ),
]


def routes_for(disposal: str) -> frozenset[DisposalRoute]:
    """The routes the city's disposal text allows, e.g. "Sperrmüllabholung, Wertstoffhof"."""
    text = disposal.casefold()
    return frozenset(route for pattern, route in _ROUTE_WORDS if re.search(pattern, text))


class Status(StrEnum):
    APPROVAL_POSSIBLE = "approval_possible"  # the user may approve; nothing happens by itself
    REFERRAL = "referral"  # to the city's waste advice service
    NEW_PHOTO = "new_photo"  # or a text description


class CheckResult(BaseModel):
    status: Status
    reason: str
    rule: str | None = None  # which rule applied, for evaluation and debugging


def _referral(reason: str, rule: str) -> CheckResult:
    return CheckResult(
        status=Status.REFERRAL,
        reason=f"{reason} Bitte bei der Abfallberatung nachfragen.",
        rule=rule,
    )


def _verified_entry(
    citation: Citation | None, guide: Mapping[str, WasteEntry]
) -> WasteEntry | None:
    """The city's entry the citation names, if it exists with exactly this disposal text."""
    if citation is None:
        return None
    entry = guide.get(citation.waste_type)
    if entry is None or entry.disposal != citation.disposal:
        return None
    return entry


def check(
    recognition: Recognition, proposal: Proposal, guide: Mapping[str, WasteEntry]
) -> CheckResult:
    """`guide` is the waste guide by waste type (`waste_guide.lookup`), the only trusted source."""
    # Rule 4 first: no other rule can rely on an uncertain recognition.
    if recognition.confidence == Confidence.LOW:
        return CheckResult(
            status=Status.NEW_PHOTO,
            reason="Der Gegenstand ist nicht sicher erkannt. Bitte ein neues Foto oder eine "
            "kurze Beschreibung.",
            rule="uncertain_recognition",
        )

    if recognition.multiple_items:
        return CheckResult(
            status=Status.NEW_PHOTO,
            reason="Auf dem Foto sind mehrere Gegenstände. Bitte nur einen pro Foto.",
            rule="multiple_items",
        )

    if proposal.action != Action.DISPOSE:
        verb = {Action.SELL: "Verkaufen", Action.DONATE: "Spenden"}[proposal.action]
        if recognition.is_hazardous and recognition.condition == Condition.DAMAGED:
            # A damaged battery or device can catch fire or leak: not for the next owner.
            return _referral(
                "Beschädigte Akkus, Elektrogeräte und Chemikalien nicht weitergeben.",
                "no_reuse_of_damaged_hazardous",
            )
        reason = f"{verb} ist ohne Entsorgungsregel möglich."
        if recognition.is_hazardous:
            reason += " Vorher prüfen, ob es sicher funktioniert und nichts ausläuft."
        return CheckResult(status=Status.APPROVAL_POSSIBLE, reason=reason)

    route = proposal.disposal_route
    if route is None:
        return _referral("Für diesen Gegenstand ist keine passende Regel belegt.", "no_citation")

    entry = _verified_entry(proposal.citation, guide)

    # Rule 1 before the citation rules, so the user learns the actual reason.
    # Hazardous items and electrical devices never go into a household bin, except where the
    # city's own entry says so (HOUSEHOLD_BIN_EXCEPTIONS).
    if recognition.is_hazardous and route in HOUSEHOLD_BINS:
        exception = (
            not recognition.has_battery
            and entry is not None
            and HOUSEHOLD_BIN_EXCEPTIONS.get((recognition.category, entry.waste_type)) == route
        )
        if not exception:
            return _referral(
                "Gefahrgut und Elektrogeräte gehören nie in den Hausmüll.",
                "no_hazardous_in_household_bins",
            )
    else:
        allowed = allowed_routes(recognition)
        if allowed is not None and route not in allowed:
            return _referral(
                "Dieser Weg ist für Gefahrgut und Elektrogeräte nicht vorgesehen.",
                "route_not_allowed_for_hazardous",
            )

    # Rule 3: no disposal proposal without a citation that really is in the waste guide.
    if proposal.citation is None:
        return _referral("Für diesen Gegenstand ist keine passende Regel belegt.", "no_citation")
    if entry is None:
        return _referral(
            "Die genannte Regel steht so nicht im Abfall-ABC.",
            "citation_not_in_waste_guide",
        )
    if route not in routes_for(entry.disposal):
        return _referral(
            "Der vorgeschlagene Weg passt nicht zur Regel im Abfall-ABC.",
            "route_not_in_citation",
        )

    # Rule 2: cooling and heating devices only via scrap metal collection or landfill Brandholz.
    if (
        recognition.category == Category.COOLING_HEATING_DEVICE
        and route not in COOLING_DEVICE_ROUTES
    ):
        return CheckResult(
            status=Status.REFERRAL,
            reason="Kühl- und Wärmegeräte nimmt nur die Metallabfuhr oder die Deponie "
            "Brandholz an.",
            rule="cooling_device_only_scrap_metal_or_landfill",
        )

    # The reason quotes the city's text, never the model's.
    return CheckResult(
        status=Status.APPROVAL_POSSIBLE,
        reason=f"Laut Abfall-ABC: {entry.waste_type} → {entry.disposal}.",
    )
