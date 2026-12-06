"""Savings interest calculation policy."""

from decimal import Decimal, ROUND_HALF_UP


CENT = Decimal("0.01")


def calculate_monthly_interest(balance: Decimal, monthly_rate: Decimal) -> Decimal:
    """Interest = balance x monthly rate, rounded half-up to cents.

    The credited value becomes principal for the next monthly period. Rates are
    monthly (not annualized); callers enforce at most one credit per month.
    """

    if not balance.is_finite() or balance < 0:
        raise ValueError("balance must be finite and non-negative")
    if not monthly_rate.is_finite() or not Decimal("0") <= monthly_rate <= Decimal("1"):
        raise ValueError("monthly rate must be between 0 and 1")
    return (balance * monthly_rate).quantize(CENT, rounding=ROUND_HALF_UP)
