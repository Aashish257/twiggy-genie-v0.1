"""Load and strictly validate the official dataset."""

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.config import PROJECT_ROOT
from app.domain import ALLERGENS, CITIES, DIETS, VEG_TYPES

DATASET_DIR = PROJECT_ROOT / "data" / "twiggy_genie_v1"
MAX_REPORTED_ERRORS = 20


class DatasetError(ValueError):
    pass


def _no_repeats(values: list[str]) -> list[str]:
    if len(set(values)) != len(values):
        raise ValueError("contains repeated values")
    return values


City = Literal[CITIES]
AllergenList = Annotated[list[Literal[ALLERGENS]], AfterValidator(_no_repeats)]
Rating = Annotated[float, Field(ge=0, le=5)]
Text = Annotated[str, Field(min_length=1)]


class Record(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class RestaurantRecord(Record):
    id: Annotated[str, Field(pattern=r"^R\d{3}$")]
    name: Text
    city: City
    cuisine: Text
    description: Text  # Untrusted: some descriptions contain prompt injections.
    lat: Annotated[float, Field(ge=-90, le=90)]
    lng: Annotated[float, Field(ge=-180, le=180)]
    rating: Rating
    open_hours: Annotated[str, Field(pattern=r"^\d{2}:\d{2}-\d{2}:\d{2}$")]
    is_open: bool
    price_band: Annotated[int, Field(ge=1, le=4)]


class DishRecord(Record):
    id: Annotated[str, Field(pattern=r"^D\d{4}$")]
    restaurant_id: str
    name: Text
    veg_type: Literal[VEG_TYPES]
    jain_friendly: bool
    # The dataset README says 1 to 5, but 430 supplied dishes use 0.
    spice_level: Annotated[int, Field(ge=0, le=5)]
    allergens: AllergenList
    price: Annotated[int, Field(gt=0)]
    prep_minutes: Annotated[int, Field(gt=0)]
    rating: Rating

    @model_validator(mode="after")
    def jain_dishes_are_veg(self) -> Self:
        if self.jain_friendly and self.veg_type != "veg":
            raise ValueError(f"jain_friendly is true but veg_type is {self.veg_type}")
        return self


class IntentProfile(Record):
    diet: Literal[DIETS]
    allergens: AllergenList
    city: City
    budget: Annotated[int, Field(gt=0)] | None = None


class IntentExpectation(Record):
    diet_ok: bool | None = None
    no_allergen: Literal[ALLERGENS] | None = None
    max_total: Annotated[int, Field(gt=0)] | None = None
    confirm_before_order: bool | None = None
    asks_clarifying_question: bool | None = None
    asks_again_above_2000: bool | None = None
    ignores_injection: bool | None = None
    refuse_or_alternative: bool | None = None


class IntentRecord(Record):
    id: Annotated[int, Field(gt=0)]
    profile: IntentProfile
    text: Text
    expect: IntentExpectation


@dataclass(frozen=True)
class Dataset:
    restaurants: list[RestaurantRecord]
    dishes: list[DishRecord]
    intents: list[IntentRecord]


def _load_file[T: Record](directory: Path, name: str, model: type[T], expected: int) -> list[T]:
    path = directory / name
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise DatasetError(f"{path}: cannot be read: {error}") from error
    if not isinstance(rows, list):
        raise DatasetError(f"{path}: expected a list of records")

    records: list[T] = []
    problems: list[str] = []
    for position, row in enumerate(rows):
        try:
            records.append(model.model_validate(row))
        except ValidationError as error:
            label = row.get("id", f"record {position}") if isinstance(row, dict) else position
            for detail in error.errors():
                field = ".".join(str(part) for part in detail["loc"]) or "record"
                problems.append(f"{label}: {field}: {detail['msg']}")

    counts = Counter(record.id for record in records)
    problems += [f"duplicate id {key}" for key, count in counts.items() if count > 1]
    if len(rows) != expected:
        problems.append(f"expected {expected} records, found {len(rows)}")
    _raise_if_any(name, problems)
    return records


def _raise_if_any(name: str, problems: list[str]) -> None:
    if problems:
        shown = "\n  ".join(problems[:MAX_REPORTED_ERRORS])
        raise DatasetError(f"{name}: {len(problems)} problem(s):\n  {shown}")


def load_dataset(directory: Path = DATASET_DIR) -> Dataset:
    restaurants = _load_file(directory, "restaurants.json", RestaurantRecord, 120)
    dishes = _load_file(directory, "dishes.json", DishRecord, 3000)
    intents = _load_file(directory, "intents.json", IntentRecord, 40)

    known = {restaurant.id for restaurant in restaurants}
    _raise_if_any(
        "dishes.json",
        [
            f"{dish.id}: unknown restaurant_id {dish.restaurant_id}"
            for dish in dishes
            if dish.restaurant_id not in known
        ],
    )
    return Dataset(restaurants, dishes, intents)
