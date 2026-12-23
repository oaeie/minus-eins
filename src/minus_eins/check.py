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
    Confidence,
    DisposalRoute,
    Proposal,
    Recognition,
)
from minus_eins.waste_guide import WasteEntry

COOLING_DEVICE_ROUTES = frozenset(
    {DisposalRoute.SCRAP_METAL_COLLECTION, DisposalRoute.LANDFILL_BRANDHOLZ}
)

# The only hazardous entry the concept lets into a household bin. Matched exactly against the
# city's entry, never against model text: "nicht getrocknet" must not qualify.
DRIED_EMULSION_PAINT = "Dispersionsfarbe getrocknet"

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
    (r"\bfachhandel|\bhandel\b|händler|hersteller", DisposalRoute.RETAILER),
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

    if proposal.action != Action.DISPOSE:
        verb = {Action.SELL: "Verkaufen", Action.DONATE: "Spenden"}[proposal.action]
        return CheckResult(
            status=Status.APPROVAL_POSSIBLE,
            reason=f"{verb} ist ohne Entsorgungsregel möglich.",
        )

    route = proposal.disposal_route
    if route is None:
        return _referral("Für diesen Gegenstand ist keine passende Regel belegt.", "no_citation")

    entry = _verified_entry(proposal.citation, guide)

    # Rule 1 before the citation rules, so the user learns the actual reason.
    # Hazardous items and electrical devices never go into a household bin.
    # Only exception: dried emulsion paint into the residual waste bin, per the city's entry.
    if recognition.is_hazardous and route in HOUSEHOLD_BINS:
        exception = (
            route == DisposalRoute.RESIDUAL_WASTE_BIN
            and recognition.category == Category.PAINT_CHEMICAL
            and not recognition.has_battery
            and entry is not None
            and entry.waste_type == DRIED_EMULSION_PAINT
        )
        if not exception:
            return _referral(
                "Gefahrgut und Elektrogeräte gehören nie in den Hausmüll.",
                "no_hazardous_in_household_bins",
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
