"""Data models. Pydantic checks at runtime what TypeScript only checks at build time."""

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints


class Category(StrEnum):
    BATTERY = "battery"
    ELECTRICAL_DEVICE = "electrical_device"
    COOLING_HEATING_DEVICE = "cooling_heating_device"
    LIGHTING = "lighting"
    PAINT_CHEMICAL = "paint_chemical"
    TEXTILE = "textile"
    FURNITURE = "furniture"
    MEDIA = "media"
    TOY = "toy"
    HOUSEHOLD = "household"
    PACKAGING = "packaging"
    OTHER = "other"


# Must never end up in a household bin. A toy with a battery counts via `has_battery`.
HAZARDOUS = frozenset(
    {
        Category.BATTERY,
        Category.ELECTRICAL_DEVICE,
        Category.COOLING_HEATING_DEVICE,
        Category.LIGHTING,
        Category.PAINT_CHEMICAL,
    }
)


class Condition(StrEnum):
    LIKE_NEW = "like_new"
    USED = "used"
    DAMAGED = "damaged"
    UNCLEAR = "unclear"


class Confidence(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Recognition(BaseModel):
    """What the photo shows. Not yet a proposal where it should go."""

    item: str = Field(min_length=2, max_length=80)
    category: Category
    condition: Condition
    has_battery: bool
    confidence: Confidence
    # Several items of equal weight: a proposal for one of them would be a guess.
    multiple_items: bool = False

    @property
    def is_hazardous(self) -> bool:
        return self.category in HAZARDOUS or self.has_battery


class Usage(BaseModel):
    """Tokens and duration of one call, including a retry."""

    input_tokens: int = 0
    output_tokens: int = 0
    milliseconds: int = 0


class Action(StrEnum):
    SELL = "sell"
    DONATE = "donate"
    DISPOSE = "dispose"


class DisposalRoute(StrEnum):
    """The routes from the city's waste guide, condensed to fixed values."""

    RESIDUAL_WASTE_BIN = "residual_waste_bin"
    ORGANIC_BIN = "organic_bin"
    PAPER_BIN = "paper_bin"
    YELLOW_BAG = "yellow_bag"
    RECYCLING_CENTER = "recycling_center"
    GLASS_CONTAINER = "glass_container"  # "Wertstoffstationen" in the city's text
    HAZARDOUS_WASTE_COLLECTION = "hazardous_waste_collection"
    SCRAP_METAL_COLLECTION = "scrap_metal_collection"
    LANDFILL_BRANDHOLZ = "landfill_brandholz"
    BULKY_WASTE_COLLECTION = "bulky_waste_collection"
    GREEN_WASTE_COLLECTION = "green_waste_collection"
    USED_CLOTHING_COLLECTION = "used_clothing_collection"
    RETAILER = "retailer"
    PRIVATE_DISPOSAL_COMPANY = "private_disposal_company"


# The bins at the house. Hazardous items must go into none of them.
HOUSEHOLD_BINS = frozenset(
    {
        DisposalRoute.RESIDUAL_WASTE_BIN,
        DisposalRoute.ORGANIC_BIN,
        DisposalRoute.PAPER_BIN,
        DisposalRoute.YELLOW_BAG,
    }
)


# Blank strings must not count as evidence; long ones are not a quote from the guide.
CitationText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
]


class Citation(BaseModel):
    """An entry from the waste guide that a proposal relies on. Text stays in German.

    Written by the model, so `check` only trusts it after looking it up in the real guide.
    """

    waste_type: CitationText
    disposal: CitationText
    source: CitationText


class Proposal(BaseModel):
    """What the agent proposes. `check` verifies it before it is shown."""

    action: Action
    disposal_route: DisposalRoute | None = None
    citation: Citation | None = None
    reasoning: str = Field(min_length=2, max_length=500)
