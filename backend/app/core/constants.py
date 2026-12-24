"""Domain constants grounded directly in the official Twiggy Genie v1 dataset."""

from typing import Dict, List, Optional, Tuple

# User dietary preferences (exact API & eval spec)
DIET_VALUES: Tuple[str, ...] = ("veg", "nonveg", "jain", "eggetarian")

# Dataset dish veg_type values
DISH_VEG_TYPES: Tuple[str, ...] = ("veg", "egg", "nonveg")

# Order lifecycle states
ORDER_STATUSES: Tuple[str, ...] = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
    "CANCELLED",
)

# Confirmation statuses
CONFIRMATION_STATUSES: Tuple[str, ...] = (
    "PENDING",
    "CONFIRMED",
    "USED",
    "EXPIRED",
    "CANCELLED",
)

# Chat message roles
MESSAGE_ROLES: Tuple[str, ...] = ("user", "assistant", "tool", "system")

# Canonical allergens observed in twiggy_genie_v1/dishes.json:
# dairy, gluten, soy, peanut, tree_nut, egg, shellfish
CANONICAL_ALLERGENS: Tuple[str, ...] = (
    "dairy",
    "egg",
    "gluten",
    "peanut",
    "shellfish",
    "soy",
    "tree_nut",
)

# Aliases normalize plural / alternate spellings (e.g. "peanuts" -> "peanut")
ALLERGEN_ALIASES: Dict[str, str] = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "moongphali": "peanut",
    "mungfali": "peanut",
    "मूंगफली": "peanut",
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "nuts": "tree_nut",
    "nut": "tree_nut",
    "cashew": "tree_nut",
    "kaju": "tree_nut",
    "काजू": "tree_nut",
    "almond": "tree_nut",
    "badam": "tree_nut",
    "बादाम": "tree_nut",
    "pista": "tree_nut",
    "dairy": "dairy",
    "milk": "dairy",
    "doodh": "dairy",
    "dudh": "dairy",
    "दूध": "dairy",
    "lactose": "dairy",
    "gluten": "gluten",
    "wheat": "gluten",
    "gehun": "gluten",
    "gehu": "gluten",
    "गेहूं": "gluten",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
    "सोया": "soy",
    "egg": "egg",
    "eggs": "egg",
    "anda": "egg",
    "ande": "egg",
    "अंडा": "egg",
    "अंडे": "egg",
    "shellfish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "jhinga": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish",
    "lobster": "shellfish",
}

# Approximate city center coordinates matching the 6 dataset cities (for ETA fallback)
CITY_COORDINATES: Dict[str, Tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}

CITY_LOOKUP: Dict[str, str] = {k.lower(): k for k in CITY_COORDINATES}


def normalize_diet(value: Optional[str]) -> str:
    """Normalize user diet string to one of veg, nonveg, jain, eggetarian."""
    if not value:
        raise ValueError(f"Diet is required. Supported values: {', '.join(DIET_VALUES)}")
    cleaned = value.strip().lower().replace("-", "").replace("_", "").replace(" ", "")
    aliases = {
        "veg": "veg",
        "vegetarian": "veg",
        "shakahari": "veg",
        "शाकाहारी": "veg",
        "nonveg": "nonveg",
        "nonvegetarian": "nonveg",
        "maansahari": "nonveg",
        "mansahari": "nonveg",
        "मांसाहारी": "nonveg",
        "jain": "jain",
        "जैन": "jain",
        "eggetarian": "eggetarian",
        "egg": "eggetarian",
        "eggtarian": "eggetarian",
        "andahari": "eggetarian",
    }
    if cleaned not in aliases:
        raise ValueError(
            f"Unsupported diet '{value}'. Supported values: {', '.join(DIET_VALUES)}"
        )
    return aliases[cleaned]


def normalize_allergen(value: str) -> str:
    """Normalize a single allergen token into canonical dataset form."""
    cleaned = value.strip().lower().replace("-", "_")
    if cleaned in ALLERGEN_ALIASES:
        return ALLERGEN_ALIASES[cleaned]
    compact = " ".join(cleaned.replace("_", " ").split())
    if compact in ALLERGEN_ALIASES:
        return ALLERGEN_ALIASES[compact]
    return compact.replace(" ", "_")


def normalize_allergens(values: Optional[List[str]]) -> List[str]:
    """Deduplicate and sort canonical allergen strings."""
    if not values:
        return []
    normalized = set()
    for raw in values:
        if raw is None:
            continue
        text = str(raw).strip()
        if not text:
            continue
        normalized.add(normalize_allergen(text))
    return sorted(normalized)


def normalize_city(value: Optional[str]) -> Optional[str]:
    """Normalize known city casing while preserving custom city strings."""
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    return CITY_LOOKUP.get(cleaned.lower(), cleaned)


def default_coords_for_city(city: Optional[str]) -> Tuple[Optional[float], Optional[float]]:
    """Return city center (lat, lng) if city is known."""
    if not city:
        return None, None
    canonical = CITY_LOOKUP.get(city.strip().lower())
    if not canonical:
        return None, None
    return CITY_COORDINATES[canonical]
