"""Request/response contracts shared by REST and future MCP adapters."""
from typing import Literal
import re
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
CITIES = ("Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune")
ALLERGENS = frozenset({"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"})
ALIASES = {
    "peanuts": "peanut", "eggs": "egg", "tree_nuts": "tree_nut",
    "treenut": "tree_nut", "treenuts": "tree_nut", "soya": "soy", "milk": "dairy",
    "shell_fish": "shellfish", "shellfishes": "shellfish",
}


def normalize_allergens(values: list[str]) -> list[str]:
    normalized = set()
    for original in values:
        value = re.sub(r"[ -]+", "_", original.strip().casefold())
        value = ALIASES.get(value, value)
        if value not in ALLERGENS:
            raise ValueError("Unknown allergen; use a supported catalogue allergen")
        normalized.add(value)
    return sorted(normalized)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProfileFields(Input):
    diet: Diet
    allergens: list[str] = Field(default_factory=list, max_length=30)
    city: str
    budget: int | None = Field(default=None, strict=True, gt=0, le=1_000_000)
    address: str | None = Field(default=None, max_length=500)
    lat: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    lng: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)

    @field_validator("allergens")
    @classmethod
    def validate_allergens(cls, values):
        return normalize_allergens(values)

    @field_validator("city")
    @classmethod
    def validate_city(cls, value):
        cities = {city.casefold(): city for city in CITIES}
        key = value.strip().casefold()
        if key not in cities:
            raise ValueError("Unsupported city")
        return cities[key]

    @field_validator("address")
    @classmethod
    def validate_address(cls, value):
        return value.strip() or None if value is not None else None

    @model_validator(mode="after")
    def validate_coordinates(self):
        if (self.lat is None) != (self.lng is None):
            raise ValueError("Latitude and longitude must be provided together")
        return self


class Credentials(Input):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value):
        value = value.strip().casefold()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Invalid email address")
        return value


class Signup(ProfileFields, Credentials):
    pass


class EvalProfile(Input):
    # Exactly the organizer's request fields, with optional budget.
    diet: Diet
    allergens: list[str] = Field(default_factory=list, max_length=30)
    city: str
    budget: int | None = Field(default=None, strict=True, gt=0, le=1_000_000)

    @model_validator(mode="after")
    def validate_profile(self):
        profile = ProfileFields(**self.model_dump())
        self.allergens = profile.allergens
        self.city = profile.city
        return self


class ProfileOut(ProfileFields):
    model_config = ConfigDict(from_attributes=True)
    id: str
    email: str | None
    is_eval: bool


class TokenOut(BaseModel):
    token: str
