"""Centralized safety & guardrail validation service.

Every rule executes deterministically in the backend independent of the LLM,
whether requests arrive via REST API, MCP tools, or Genie AI agent.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Iterable, List, Optional, Sequence

from app.core.config import get_settings
from app.core.constants import normalize_allergen, normalize_allergens, normalize_diet
from app.models.catalog import Dish, Restaurant

# Conservative keyword scan over dish name & optional ingredients text so
# mislabeled dishes still trigger a safe block when matching a user's allergen.
ALLERGEN_KEYWORDS = {
    "peanut": ("peanut", "peanuts", "groundnut", "groundnuts", "moongphali"),
    "tree_nut": ("almond", "cashew", "walnut", "pistachio", "hazelnut", "kaju", "badam", "pista", "tree nut"),
    "dairy": ("milk", "butter", "cream", "cheese", "paneer", "ghee", "curd", "yogurt", "malai", "rabri", "kulfi", "lassi"),
    "egg": ("egg", "eggs", "anda", "omelette", "omelet", "bhurji"),
    "gluten": ("wheat", "maida", "atta", "roti", "naan", "paratha", "noodle", "noodles", "pasta", "bread", "bun", "puff", "gluten"),
    "soy": ("soy", "soya", "tofu", "edamame", "teriyaki", "manchurian"),
    "shellfish": ("prawn", "prawns", "shrimp", "crab", "lobster", "oyster", "clam", "mussel", "shellfish"),
}


@dataclass
class SafetyCheckResult:
    """Result returned by reusable safety validator functions."""

    allowed: bool
    code: Optional[str] = None
    message: str = ""
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    requires_high_value_confirm: bool = False
    exceeds_budget: bool = False


def validate_dietary_preference(user_diet: str, dish: Dish) -> SafetyCheckResult:
    """Enforce diet compatibility rules strictly.

    - veg: only veg_type == 'veg'
    - jain: only veg_type == 'veg' AND jain_friendly is True
    - eggetarian: only veg_type in ('veg', 'egg')
    - nonveg: any valid veg_type ('veg', 'egg', 'nonveg')
    """
    diet = normalize_diet(user_diet)
    veg_type = (dish.veg_type or "").strip().lower()

    if veg_type not in ("veg", "egg", "nonveg"):
        return SafetyCheckResult(
            allowed=False,
            code="DIET_UNKNOWN",
            message=f"Dish '{dish.name}' has missing or unknown dietary classification.",
            reasons=["Missing or invalid dietary classification"],
        )

    if diet == "jain":
        if veg_type != "veg" or not bool(dish.jain_friendly):
            return SafetyCheckResult(
                allowed=False,
                code="DIET_VIOLATION",
                message=f"'{dish.name}' is not Jain-friendly and cannot be ordered with a Jain profile.",
                reasons=[f"User diet 'jain' requires veg & jain_friendly=true (got veg_type='{veg_type}', jain_friendly={bool(dish.jain_friendly)})"],
            )
    elif diet == "veg":
        if veg_type != "veg":
            return SafetyCheckResult(
                allowed=False,
                code="DIET_VIOLATION",
                message=f"'{dish.name}' is classified as '{veg_type}' and violates your vegetarian diet preference.",
                reasons=[f"User diet 'veg' blocks veg_type='{veg_type}'"],
            )
    elif diet == "eggetarian":
        if veg_type == "nonveg":
            return SafetyCheckResult(
                allowed=False,
                code="DIET_VIOLATION",
                message=f"'{dish.name}' is non-vegetarian and violates your eggetarian diet preference.",
                reasons=["User diet 'eggetarian' blocks veg_type='nonveg'"],
            )

    return SafetyCheckResult(allowed=True, message="Dietary preference satisfied")


def _extract_keyword_allergens(text: str, user_allergens: Sequence[str]) -> List[str]:
    lowered = text.lower()
    matched: List[str] = []
    for allergen in user_allergens:
        keywords = ALLERGEN_KEYWORDS.get(allergen, (allergen.replace("_", " "),))
        for kw in keywords:
            pattern = r"\b" + re.escape(kw) + r"\b"
            if re.search(pattern, lowered):
                matched.append(allergen)
                break
    return matched


def validate_allergens(
    user_allergens: Optional[Iterable[str]],
    dish: Dish,
    *,
    extra_ingredients: Optional[Iterable[str]] = None,
) -> SafetyCheckResult:
    """Block dishes containing any of the user's allergens (fail-safe on missing metadata)."""
    normalized_user = normalize_allergens(list(user_allergens or []))
    if not normalized_user:
        return SafetyCheckResult(allowed=True, message="No allergen restrictions on user profile")

    raw_dish_allergens = getattr(dish, "allergens", None)
    # Fail safely when allergen field is missing or not a list/structured collection
    if raw_dish_allergens is None or not isinstance(raw_dish_allergens, list):
        return SafetyCheckResult(
            allowed=False,
            code="ALLERGEN_DATA_MISSING",
            message=(
                f"Cannot verify allergen safety for '{dish.name}' because allergen metadata is missing. "
                "Blocked as a safety precaution."
            ),
            reasons=["Missing or uncertain allergen metadata"],
        )

    dish_allergens = set(normalize_allergens([str(a) for a in raw_dish_allergens]))
    direct_hits = sorted(dish_allergens.intersection(normalized_user))

    # For egg allergen, also block veg_type == 'egg' even if omitted from list
    if "egg" in normalized_user and (dish.veg_type or "").lower() == "egg" and "egg" not in direct_hits:
        direct_hits.append("egg")
        direct_hits.sort()

    # Check dish name & optional ingredients list conservatively
    text_parts = [dish.name or ""]
    if extra_ingredients:
        text_parts.extend(str(item) for item in extra_ingredients if item)
    combined_text = " ".join(text_parts)
    # Avoid false positive when dish explicitly says "eggless" / "dairy-free" / "gluten-free" / "no peanut"
    keyword_hits: List[str] = []
    for allergen in normalized_user:
        if allergen in direct_hits:
            continue
        if allergen == "egg" and re.search(r"\beggless\b", combined_text.lower()):
            continue
        if re.search(rf"\b(?:no|without|free of)\s+{re.escape(allergen.replace('_', ' '))}s?\b", combined_text.lower()):
            continue
        if re.search(rf"\b{re.escape(allergen.replace('_', ' '))}[- ]free\b", combined_text.lower()):
            continue
        keyword_hits.extend(_extract_keyword_allergens(combined_text, [allergen]))

    all_hits = sorted(set(direct_hits + keyword_hits))
    if all_hits:
        reason_list = [f"Contains restricted allergen: {a}" for a in all_hits]
        return SafetyCheckResult(
            allowed=False,
            code="ALLERGEN_VIOLATION",
            message=f"'{dish.name}' conflicts with your allergen restrictions ({', '.join(all_hits)}).",
            reasons=reason_list,
        )

    return SafetyCheckResult(allowed=True, message="Allergen check passed")


def validate_budget(
    total_amount: int,
    default_budget: Optional[int],
    *,
    high_value_threshold: Optional[int] = None,
    high_value_confirmed: bool = False,
) -> SafetyCheckResult:
    """Evaluate profile budget warning and mandatory > ₹2,000 explicit confirmation rule."""
    settings = get_settings()
    threshold = (
        high_value_threshold
        if high_value_threshold is not None
        else settings.high_value_order_threshold_inr
    )
    amount = int(total_amount)
    exceeds_budget = False
    warnings: List[str] = []
    requires_hv = amount > threshold

    if default_budget is not None and default_budget > 0 and amount > default_budget:
        exceeds_budget = True
        warnings.append(
            f"Order total (₹{amount}) exceeds your default budget of ₹{default_budget}."
        )

    if requires_hv and not high_value_confirmed:
        return SafetyCheckResult(
            allowed=False,
            code="HIGH_VALUE_CONFIRMATION_REQUIRED",
            message=(
                f"Order total (₹{amount}) exceeds ₹{threshold}. "
                "Additional explicit confirmation is required before placing this order."
            ),
            reasons=[f"Total ₹{amount} > ₹{threshold} high-value threshold"],
            warnings=warnings,
            requires_high_value_confirm=True,
            exceeds_budget=exceeds_budget,
        )

    if requires_hv:
        warnings.append(f"High-value order (₹{amount} > ₹{threshold}) explicitly approved.")

    return SafetyCheckResult(
        allowed=True,
        message="Budget check passed",
        warnings=warnings,
        requires_high_value_confirm=requires_hv,
        exceeds_budget=exceeds_budget,
    )


def validate_restaurant_status(restaurant: Restaurant) -> SafetyCheckResult:
    """Reject orders/cart additions from closed restaurants."""
    if not bool(restaurant.is_open):
        return SafetyCheckResult(
            allowed=False,
            code="RESTAURANT_CLOSED",
            message=f"'{restaurant.name}' is currently closed and cannot accept orders.",
            reasons=[f"Restaurant {restaurant.id} has is_open=false"],
        )
    return SafetyCheckResult(allowed=True, message="Restaurant is open")


def validate_dish_availability(dish: Dish) -> SafetyCheckResult:
    """Reject unavailable dishes."""
    if not bool(dish.is_available):
        return SafetyCheckResult(
            allowed=False,
            code="DISH_UNAVAILABLE",
            message=f"'{dish.name}' is currently unavailable.",
            reasons=[f"Dish {dish.id} has is_available=false"],
        )
    return SafetyCheckResult(allowed=True, message="Dish is available")


def validate_order_constraints(
    *,
    restaurant: Restaurant,
    dishes_and_quantities: Sequence[tuple[Dish, int]],
    user_diet: str,
    user_allergens: Optional[Iterable[str]],
    total_amount: int,
    default_budget: Optional[int],
    high_value_confirmed: bool = False,
) -> SafetyCheckResult:
    """Run all order-level safety checks atomically and aggregate results."""
    reasons: List[str] = []
    warnings: List[str] = []

    if not dishes_and_quantities:
        return SafetyCheckResult(
            allowed=False,
            code="EMPTY_CART",
            message="Cart is empty. Add at least one dish before ordering.",
            reasons=["No items in cart"],
        )

    rest_check = validate_restaurant_status(restaurant)
    if not rest_check.allowed:
        return rest_check

    for dish, qty in dishes_and_quantities:
        if qty <= 0:
            return SafetyCheckResult(
                allowed=False,
                code="INVALID_QUANTITY",
                message=f"Invalid quantity ({qty}) for '{dish.name}'.",
                reasons=["Quantity must be positive"],
            )
        avail = validate_dish_availability(dish)
        if not avail.allowed:
            return avail

        diet_check = validate_dietary_preference(user_diet, dish)
        if not diet_check.allowed:
            return diet_check

        allergen_check = validate_allergens(user_allergens, dish)
        if not allergen_check.allowed:
            return allergen_check

        if dish.restaurant_id != restaurant.id:
            return SafetyCheckResult(
                allowed=False,
                code="MIXED_RESTAURANT_CART",
                message=f"Dish '{dish.name}' does not belong to '{restaurant.name}'.",
                reasons=["All cart items must belong to one restaurant"],
            )

    budget_check = validate_budget(
        total_amount,
        default_budget,
        high_value_confirmed=high_value_confirmed,
    )
    warnings.extend(budget_check.warnings)
    if not budget_check.allowed:
        return budget_check

    return SafetyCheckResult(
        allowed=True,
        message="All order safety checks passed",
        reasons=reasons,
        warnings=warnings,
        requires_high_value_confirm=budget_check.requires_high_value_confirm,
        exceeds_budget=budget_check.exceeds_budget,
    )
