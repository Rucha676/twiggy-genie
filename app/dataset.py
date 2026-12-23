"""Load and validate the official catalogue. Never writes to data/official."""
import json
from pathlib import Path
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

DATA = Path(__file__).resolve().parents[1] / "data" / "official"
Allergen = Literal["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"]

class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

class RestaurantIn(Strict):
    id: str = Field(pattern=r"^R\d{3}$")
    name: str
    city: str
    cuisine: str
    description: str  # untrusted text
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    rating: float = Field(ge=0, le=5)
    open_hours: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$")
    is_open: bool
    price_band: int = Field(ge=1, le=4)

class DishIn(Strict):
    id: str = Field(pattern=r"^D\d{4}$")
    restaurant_id: str
    name: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)  # README says 1-5; the data includes 0
    allergens: list[Allergen]
    price: int = Field(gt=0)
    prep_minutes: int = Field(ge=0)
    rating: float = Field(ge=0, le=5)

def load(folder: Path = DATA):
    def read(name, model):
        rows = [model(**r) for r in json.loads((folder / name).read_text(encoding="utf-8"))]
        if len({r.id for r in rows}) != len(rows):
            raise ValueError(f"duplicate ids in {name}")
        return rows
    restaurants, dishes = read("restaurants.json", RestaurantIn), read("dishes.json", DishIn)
    known = {r.id for r in restaurants}
    if any(d.restaurant_id not in known for d in dishes):
        raise ValueError("dish refers to an unknown restaurant")
    if any(d.jain_friendly and d.veg_type != "veg" for d in dishes):
        raise ValueError("non-veg dish marked Jain friendly")
    return restaurants, dishes
