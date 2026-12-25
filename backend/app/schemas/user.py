import re
from typing import Annotated, Any, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    EmailStr,
    Field,
    StrictBool,
    StringConstraints,
    model_validator,
)

from app.domain import ALLERGENS, CITIES, DIETS

_ALLERGEN_ALIASES = {"eggs": "egg", "peanuts": "peanut", "tree_nuts": "tree_nut"}
_CITY_NAMES = {city.lower(): city for city in CITIES} | {"bangalore": "Bengaluru"}


# These accept common spellings. Anything unrecognized is passed on and then
# rejected, because silently dropping an allergen would be unsafe.


def _normalize_allergen(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    name = re.sub(r"[\s-]+", "_", value.strip().lower())
    return _ALLERGEN_ALIASES.get(name, name)


def _normalize_diet(value: Any) -> Any:
    return re.sub(r"[\s_-]+", "", value.lower()) if isinstance(value, str) else value


def _normalize_city(value: Any) -> Any:
    return _CITY_NAMES.get(value.strip().lower(), value) if isinstance(value, str) else value


def _reject_bool(value: Any) -> Any:
    if isinstance(value, bool):
        raise ValueError("must be a number")
    return value


def reject_control_characters(value: str) -> str:
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        raise ValueError("must not contain control characters")
    return value


def _normalize_email(value: str) -> str:
    if not value.isascii():
        raise ValueError("must use only ASCII characters")
    return value.lower()


Allergen = Annotated[Literal[ALLERGENS], BeforeValidator(_normalize_allergen)]
Allergens = Annotated[
    list[Allergen], Field(max_length=50), AfterValidator(lambda values: sorted(set(values)))
]
# An allergy or food rule that the catalog has no data about, such as sesame
Unverified = Annotated[
    list[Annotated[str, StringConstraints(pattern=r"^[^\W\d_][\w '-]{0,39}$", strip_whitespace=True)]],
    Field(max_length=20),
    AfterValidator(lambda values: sorted({value.lower() for value in values})),
]
Diet = Annotated[Literal[DIETS], BeforeValidator(_normalize_diet)]
City = Annotated[Literal[CITIES], BeforeValidator(_normalize_city)]
Budget = Annotated[int, Field(gt=0, le=1_000_000), BeforeValidator(_reject_bool)]
Latitude = Annotated[
    float, Field(ge=-90, le=90, allow_inf_nan=False), BeforeValidator(_reject_bool)
]
Longitude = Annotated[
    float, Field(ge=-180, le=180, allow_inf_nan=False), BeforeValidator(_reject_bool)
]
Address = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
    AfterValidator(reject_control_characters),
]
Email = Annotated[EmailStr, AfterValidator(_normalize_email)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProfileCreate(Input):
    diet: Diet
    city: City
    allergens: Allergens = []
    address: Address | None = None
    lat: Latitude | None = None
    lng: Longitude | None = None
    default_budget: Budget | None = None

    @model_validator(mode="after")
    def coordinates_are_paired(self) -> Self:
        sent_together = ("lat" in self.model_fields_set) == ("lng" in self.model_fields_set)
        if not sent_together or (self.lat is None) != (self.lng is None):
            raise ValueError("lat and lng must be given together")
        return self


class ProfileUpdate(ProfileCreate):
    """Only the fields that are sent change. Diet, city and allergens cannot be null."""

    # The defaults are never used: updates read only the fields that were sent.
    diet: Diet = "veg"
    city: City = CITIES[0]
    # Not part of sign-up: the user has to switch it on themselves.
    remember_orders: StrictBool = False

    def changes(self) -> dict[str, Any]:
        return self.model_dump(exclude_unset=True)


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    diet: str
    allergens: list[str]
    city: str
    address: str | None
    lat: float | None
    lng: float | None
    default_budget: int | None
    remember_orders: bool = False
    version: int


class SessionOut(BaseModel):
    profile: ProfileOut | None


class SignupRequest(Input):
    email: Email
    password: Annotated[str, Field(min_length=8, max_length=128)]
    profile: ProfileCreate


class LoginRequest(Input):
    email: Email
    password: Annotated[str, Field(min_length=1, max_length=128)]


class EvalProfile(BaseModel):
    """The official evaluation contract. Unknown extra fields are ignored."""

    diet: Diet
    city: City
    allergens: Allergens = []
    budget: Budget | None = None


class TokenResponse(BaseModel):
    token: str
