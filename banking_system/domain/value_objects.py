"""Immutable currency and amount value objects."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import Enum

from .exceptions import InvalidAmountError


class Currency(str, Enum):
    USD = "USD"
    EUR = "EUR"
    GBP = "GBP"
    TRY = "TRY"


@dataclass(frozen=True, slots=True)
class Money:
    amount: Decimal
    currency: Currency

    def __post_init__(self) -> None:
        try:
            amount = self.amount if isinstance(self.amount, Decimal) else Decimal(str(self.amount))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise InvalidAmountError("amount must be a finite decimal value") from exc
        if not amount.is_finite():
            raise InvalidAmountError("amount must be finite")
        if not isinstance(self.currency, Currency):
            raise TypeError("currency must be a Currency value")
        object.__setattr__(self, "amount", amount)

    def _check(self, other: Money) -> None:
        if not isinstance(other, Money):
            raise TypeError("Money arithmetic requires another Money value")
        if self.currency is not other.currency:
            raise InvalidAmountError("cannot combine different currencies")

    def __add__(self, other: Money) -> Money:
        self._check(other)
        return Money(self.amount + other.amount, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._check(other)
        return Money(self.amount - other.amount, self.currency)
