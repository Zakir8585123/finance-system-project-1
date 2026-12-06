"""Educational fixed-rate investment projection; never executes a real trade."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from ..domain.exceptions import InvalidAmountError
from ..domain.value_objects import Money


CENT = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class InvestmentProjection:
    principal: Money
    annual_rate: Decimal
    months: int
    projected_value: Money
    estimated_interest: Money


def project_investment(principal: Money, annual_rate: Decimal, months: int) -> InvestmentProjection:
    """Project fixed nominal annual growth compounded monthly, rounded to cents.

    Formula: principal * (1 + annual_rate / 12) ** months. The annual rate is
    a fraction (0.06 means 6%); this is an illustrative constant-rate scenario.
    """
    if not isinstance(principal, Money) or principal.amount <= 0:
        raise InvalidAmountError("investment amount must be positive Money")
    try:
        rate = annual_rate if isinstance(annual_rate, Decimal) else Decimal(str(annual_rate))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("annual rate must be a decimal from 0 through 1") from exc
    if not rate.is_finite() or not Decimal("0") <= rate <= Decimal("1"):
        raise ValueError("annual rate must be from 0 through 1")
    if isinstance(months, bool) or not isinstance(months, int) or not 1 <= months <= 600:
        raise ValueError("investment period must be between 1 and 600 months")

    starting = principal.amount.quantize(CENT, rounding=ROUND_HALF_UP)
    monthly_rate = rate / Decimal("12")
    value = (starting * (Decimal("1") + monthly_rate) ** months).quantize(
        CENT, rounding=ROUND_HALF_UP
    )
    interest = value - starting
    return InvestmentProjection(
        principal=Money(starting, principal.currency),
        annual_rate=rate,
        months=months,
        projected_value=Money(value, principal.currency),
        estimated_interest=Money(interest, principal.currency),
    )
