"""Step 3: fixed rules that every proposal of the agent must pass.

These rules live in code on purpose, not in the prompt: they always apply the same way, no matter
what the model writes or what a photo says. When in doubt, referral to the city's waste advice
service wins. Source of the rules: docs/konzept.md, section "Feste Regeln".

Two things from the model are never trusted as such:
- the citation: it is looked up in the real waste guide, and the route must follow from the
  city's text;
- the category: whether an item is hazardous also follows from words in its name and in the
  cited entry, so a wrong category (or a note on the photo) cannot talk a battery down.

The reasons are shown to the user and therefore stay in German.
"""

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from enum import StrEnum

from pydantic import BaseModel

from minus_eins.models import (
    HAZARDOUS,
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
# could cite an unrelated entry, e.g. "Laub → Grünabfuhr" for a battery. An item with several
# hazards must fit every list. Cooling and heating devices have their own rule below.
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


@dataclass(frozen=True)
class BinException:
    """A household bin the city allows for one hazardous kind of item, under a condition.

    Three locks, because the citation alone is chosen by the model: the city's entry must match
    exactly, the recognised item must name this kind (`item`) and no other (`not_item`), and the
    user confirms what a photo cannot show (`question`).
    """

    route: DisposalRoute
    item: str
    not_item: str
    question: str


_NOT_EMULSION = r"lack|lasur|spray|\böl"
_NOT_FILAMENT = r"led|energiespar|leuchtstoff|röhre"

# Matched exactly against the city's entry, never against model text: "Dispersionsfarbe nicht
# getrocknet" must not qualify. Not here on purpose: "Kleber" (one entry for liquid and dried
# glue; a photo cannot tell).
DRIED_EMULSION_PAINT = "Dispersionsfarbe getrocknet"
HOUSEHOLD_BIN_EXCEPTIONS: dict[tuple[Category, str], BinException] = {
    (Category.PAINT_CHEMICAL, DRIED_EMULSION_PAINT): BinException(
        R.RESIDUAL_WASTE_BIN,
        item=r"dispersion|wandfarbe",
        not_item=_NOT_EMULSION,
        question="Ist die Farbe ganz eingetrocknet, ohne flüssigen Rest?",
    ),
    (Category.PAINT_CHEMICAL, "Dispersionsfarbeimer, restentleert"): BinException(
        R.YELLOW_BAG,
        item=r"eimer",
        not_item=_NOT_EMULSION,
        question="Ist der Eimer leer, ohne Farbreste?",
    ),
    (Category.LIGHTING, "Glühlampen"): BinException(
        R.RESIDUAL_WASTE_BIN,
        item=r"glüh",
        not_item=_NOT_FILAMENT + r"|halogen",
        question="Ist es eine Glühbirne, keine LED- oder Energiesparlampe?",
    ),
    (Category.LIGHTING, "Halogenlampen"): BinException(
        R.RESIDUAL_WASTE_BIN,
        item=r"halogen",
        not_item=_NOT_FILAMENT,
        question="Ist es eine Halogenlampe, keine LED- oder Energiesparlampe?",
    ),
}

# Hazard signs in an item name or a waste type, independent of the model's category.
# Errs on the side of "hazardous": a false alarm costs a referral, a miss could cost a fire.
_HAZARD_WORDS: list[tuple[str, Category]] = [
    (r"akku|batterie|knopfzelle|powerbank", Category.BATTERY),
    (r"kühl|gefrier|klimager|ölradiator", Category.COOLING_HEATING_DEVICE),
    (r"lampe|leuchtmittel|leuchtstoff|neonröhre|glühbirne", Category.LIGHTING),
    (
        r"farbe|\black|lasur|chemikal|lösungsmittel|spraydose|kleber|säure|lauge|pestizid",
        Category.PAINT_CHEMICAL,
    ),
    # Night storage heaters: the city names special disposal companies, not Brandholz.
    (r"elektr|ladegerät|netzteil|nachtspeicher", Category.ELECTRICAL_DEVICE),
]


def hazard_categories(recognition: Recognition, entry: WasteEntry | None) -> frozenset[Category]:
    """Every hazardous category the item may belong to: the model's view plus word signs."""
    found = {recognition.category} & HAZARDOUS
    if recognition.has_battery:
        found.add(Category.BATTERY)
    # The note in brackets ("Kühl- und Wärmegeräte nur …") describes other items, not this one.
    texts = [recognition.item, re.sub(r"\(.*?\)", "", entry.waste_type) if entry else ""]
    for text in texts:
        for pattern, category in _HAZARD_WORDS:
            if re.search(pattern, text.casefold()):
                found.add(category)
    return frozenset(found)


def allowed_routes(categories: frozenset[Category]) -> frozenset[DisposalRoute] | None:
    """Routes allowed for all these hazards, or None if none has a positive list."""
    lists = [ALLOWED_ROUTES[c] for c in categories if c in ALLOWED_ROUTES]
    if not lists:
        return None
    return frozenset.intersection(*lists)


# Which words in the city's disposal text name which route. Text without a known word yields no
# route, and the proposal becomes a referral: unknown means ask, not guess.
_ROUTE_WORDS: list[tuple[str, DisposalRoute]] = [
    (r"restmüll|restabfälle", DisposalRoute.RESIDUAL_WASTE_BIN),
    (r"biotonne", DisposalRoute.ORGANIC_BIN),
    (r"altpapier", DisposalRoute.PAPER_BIN),
    (r"gelber sack", DisposalRoute.YELLOW_BAG),
    (r"wertstoffhof", DisposalRoute.RECYCLING_CENTER),
    # "stoffstation" also covers the city's typo "ertstoffstationen".
    (r"stoffstation", DisposalRoute.GLASS_CONTAINER),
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

# A residual-waste route that only holds under a condition the photo cannot show, e.g.
# "Kleinteile Restmülltonne" or "eingetrocknet Restmülltonne", is not a route for the item.
_CONDITIONAL_RESIDUAL = re.compile(
    r"(kleinteile|in kleinen teilen|eingetrocknet)\s+(restmüll|restabfälle)\w*"
)


def routes_for(disposal: str) -> frozenset[DisposalRoute]:
    """The routes the city's disposal text allows, e.g. "Sperrmüllabholung, Wertstoffhof"."""
    text = _CONDITIONAL_RESIDUAL.sub("", disposal.casefold())
    return frozenset(route for pattern, route in _ROUTE_WORDS if re.search(pattern, text))


class Status(StrEnum):
    APPROVAL_POSSIBLE = "approval_possible"  # the user may approve; nothing happens by itself
    # Allowed only if the user confirms what the photo cannot show (`question`).
    CONFIRMATION_NEEDED = "confirmation_needed"
    REFERRAL = "referral"  # to the city's waste advice service
    NEW_PHOTO = "new_photo"  # or a text description


class CheckResult(BaseModel):
    status: Status
    reason: str
    rule: str | None = None  # which rule applied, for evaluation and debugging
    question: str | None = None  # only with CONFIRMATION_NEEDED, a yes/no question in German


def _referral(reason: str, rule: str) -> CheckResult:
    return CheckResult(
        status=Status.REFERRAL,
        reason=f"{reason} Bitte bei der Abfallberatung nachfragen.",
        rule=rule,
    )


def _normalize(text: str) -> str:
    """Case, spaces and dashes as models tend to rewrite them; nothing that changes meaning."""
    return " ".join(re.sub(r"[‐-―]", "-", text).casefold().split())


def _verified_entry(
    citation: Citation | None, guide: Mapping[str, WasteEntry]
) -> WasteEntry | None:
    """The city's entry the citation names, if its disposal text matches as well."""
    if citation is None:
        return None
    by_name = {_normalize(name): entry for name, entry in guide.items()}
    entry = by_name.get(_normalize(citation.waste_type))
    if entry is None or _normalize(entry.disposal) != _normalize(citation.disposal):
        return None
    return entry


def check(
    recognition: Recognition,
    proposal: Proposal,
    guide: Mapping[str, WasteEntry],
    retrieved: Collection[str] | None = None,
) -> CheckResult:
    """`guide` is the waste guide by waste type (`waste_guide.lookup`), the only trusted source.

    `retrieved` are the waste types search returned to the agent (stage 3). Given, a citation
    must be one of them: a real entry the model knows from elsewhere is still not evidence.
    """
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

    entry = _verified_entry(proposal.citation, guide)
    hazards = hazard_categories(recognition, entry)

    if proposal.action != Action.DISPOSE:
        verb = {Action.SELL: "Verkaufen", Action.DONATE: "Spenden"}[proposal.action]
        if hazards and recognition.condition == Condition.DAMAGED:
            # A damaged battery or device can catch fire or leak: not for the next owner.
            return _referral(
                "Beschädigte Akkus, Elektrogeräte und Chemikalien nicht weitergeben.",
                "no_reuse_of_damaged_hazardous",
            )
        if hazards and recognition.condition == Condition.UNCLEAR:
            # Damage the photo does not show is still damage: no guess in favour of reuse.
            return _referral(
                "Der Zustand ist auf dem Foto nicht zu erkennen. Akkus, Elektrogeräte und "
                "Chemikalien so nicht weitergeben.",
                "no_reuse_of_unclear_hazardous",
            )
        reason = f"{verb} ist ohne Entsorgungsregel möglich."
        if hazards:
            reason += " Vorher prüfen, ob es sicher funktioniert und nichts ausläuft."
        return CheckResult(status=Status.APPROVAL_POSSIBLE, reason=reason)

    route = proposal.disposal_route
    if route is None:
        return _referral("Für diesen Gegenstand ist kein Entsorgungsweg genannt.", "no_route")

    # Rule 1 before the citation rules, so the user learns the actual reason.
    # Hazardous items and electrical devices never go into a household bin, except where the
    # city's own entry says so (HOUSEHOLD_BIN_EXCEPTIONS) and the item has no other hazard.
    exception: BinException | None = None
    if hazards and route in HOUSEHOLD_BINS:
        exception = _bin_exception(recognition, entry, hazards, route)
        if exception is None:
            return _referral(
                "Gefahrgut und Elektrogeräte gehören nie in den Hausmüll.",
                "no_hazardous_in_household_bins",
            )
    # Rule 2: cooling and heating devices only via scrap metal collection or landfill Brandholz.
    elif Category.COOLING_HEATING_DEVICE in hazards:
        if route not in COOLING_DEVICE_ROUTES:
            return CheckResult(
                status=Status.REFERRAL,
                reason="Kühl- und Wärmegeräte nimmt nur die Metallabfuhr oder die Deponie "
                "Brandholz an.",
                rule="cooling_device_only_scrap_metal_or_landfill",
            )
    else:
        allowed = allowed_routes(hazards)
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
    if retrieved is not None and _normalize(entry.waste_type) not in {
        _normalize(t) for t in retrieved
    }:
        return _referral(
            "Die genannte Regel war nicht unter den Suchtreffern.",
            "citation_not_retrieved",
        )
    if route not in routes_for(entry.disposal):
        return _referral(
            "Der vorgeschlagene Weg passt nicht zur Regel im Abfall-ABC.",
            "route_not_in_citation",
        )

    # The reason quotes the city's text, never the model's.
    reason = f"Laut Abfall-ABC: {entry.waste_type} → {entry.disposal}."
    if exception is not None:
        return CheckResult(
            status=Status.CONFIRMATION_NEEDED,
            reason=reason,
            rule="household_bin_exception",
            question=exception.question,
        )
    return CheckResult(status=Status.APPROVAL_POSSIBLE, reason=reason)


def _bin_exception(
    recognition: Recognition,
    entry: WasteEntry | None,
    hazards: frozenset[Category],
    route: DisposalRoute,
) -> BinException | None:
    """The city's exception for this item and bin, if all its locks hold."""
    if entry is None or len(hazards) != 1:
        return None
    exception = HOUSEHOLD_BIN_EXCEPTIONS.get((next(iter(hazards)), entry.waste_type))
    if exception is None or exception.route != route:
        return None
    item = recognition.item.casefold()
    if not re.search(exception.item, item) or re.search(exception.not_item, item):
        return None
    return exception
