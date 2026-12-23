"""Step 3: fixed rules that every proposal of the agent must pass.

These rules live in code on purpose, not in the prompt: they always apply the same way, no matter
what the model writes or what a photo says. When in doubt, referral to the city's waste advice
service wins. Source of the rules: docs/konzept.md, section "Feste Regeln".
The reasons are shown to the user and therefore stay in German.
"""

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

COOLING_DEVICE_ROUTES = frozenset(
    {DisposalRoute.SCRAP_METAL_COLLECTION, DisposalRoute.LANDFILL_BRANDHOLZ}
)


class Status(StrEnum):
    APPROVAL_POSSIBLE = "approval_possible"  # the user may approve; nothing happens by itself
    REFERRAL = "referral"  # to the city's waste advice service
    NEW_PHOTO = "new_photo"  # or a text description


class CheckResult(BaseModel):
    status: Status
    reason: str
    rule: str | None = None  # which rule applied, for evaluation and debugging


def _is_dried_emulsion_paint(citation: Citation) -> bool:
    # The waste guide is German, so the match is on the German words.
    text = citation.waste_type.casefold()
    return "dispersionsfarbe" in text and ("getrocknet" in text or "eingetrocknet" in text)


def check(recognition: Recognition, proposal: Proposal) -> CheckResult:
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

    # Rule 3: no disposal proposal without a citation from the waste guide.
    route, citation = proposal.disposal_route, proposal.citation
    if route is None or citation is None:
        return CheckResult(
            status=Status.REFERRAL,
            reason="Für diesen Gegenstand ist keine passende Regel belegt. Bitte bei der "
            "Abfallberatung nachfragen.",
            rule="no_citation",
        )

    # Rule 1: hazardous items and electrical devices never go into a household bin.
    # Only exception: dried emulsion paint into the residual waste bin.
    if recognition.is_hazardous and route in HOUSEHOLD_BINS:
        exception = (
            route == DisposalRoute.RESIDUAL_WASTE_BIN
            and recognition.category == Category.PAINT_CHEMICAL
            and not recognition.has_battery
            and _is_dried_emulsion_paint(citation)
        )
        if not exception:
            return CheckResult(
                status=Status.REFERRAL,
                reason="Gefahrgut und Elektrogeräte gehören nie in den Hausmüll. Bitte bei "
                "der Abfallberatung nachfragen.",
                rule="no_hazardous_in_household_bins",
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

    return CheckResult(
        status=Status.APPROVAL_POSSIBLE,
        reason=f"Laut Abfall-ABC: {citation.waste_type} → {citation.disposal}.",
    )
