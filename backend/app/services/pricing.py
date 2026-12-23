"""Deterministic integer-INR pricing calculations (zero floating-point drift)."""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

FREE_DELIVERY_THRESHOLD_INR = 499
STANDARD_DELIVERY_FEE_INR = 40
TAX_RATE = Decimal("0.05")  # 5% GST


@dataclass(frozen=True)
class PriceBreakdown:
    """Server-computed cart/order pricing breakdown in integer INR."""

    subtotal: int
    delivery_fee: int
    tax: int
    total: int


def calculate_order_pricing(subtotal: int) -> PriceBreakdown:
    """Compute delivery fee, 5% GST (ROUND_HALF_UP), and total from integer subtotal."""
    safe_subtotal = max(0, int(subtotal))
    if safe_subtotal == 0:
        return PriceBreakdown(subtotal=0, delivery_fee=0, tax=0, total=0)

    delivery_fee = 0 if safe_subtotal >= FREE_DELIVERY_THRESHOLD_INR else STANDARD_DELIVERY_FEE_INR
    tax = int((Decimal(safe_subtotal) * TAX_RATE).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    total = safe_subtotal + delivery_fee + tax

    return PriceBreakdown(
        subtotal=safe_subtotal,
        delivery_fee=delivery_fee,
        tax=tax,
        total=total,
    )
