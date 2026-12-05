"""Immutable ledger transaction and JSON-friendly serialization."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID

from .exceptions import InvalidAmountError
from .value_objects import Currency, Money


class TransactionType(str, Enum):
    DEPOSIT = "deposit"
    WITHDRAWAL = "withdrawal"
    TRANSFER = "transfer"
    INTEREST = "interest"


@dataclass(frozen=True, slots=True)
class Transaction:
    transaction_id: UUID
    transaction_type: TransactionType
    amount: Money
    occurred_at: datetime
    source_account_id: UUID | None = None
    destination_account_id: UUID | None = None
    description: str = ""
    resulting_balance: Money | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.amount, Money):
            raise TypeError("amount must be a Money value")
        if self.amount.amount <= 0:
            raise InvalidAmountError("transaction amount must be positive")
        if not isinstance(self.transaction_type, TransactionType):
            raise TypeError("transaction_type must be a TransactionType value")
        if not isinstance(self.occurred_at, datetime):
            raise TypeError("occurred_at must be a datetime")
        if self.occurred_at.tzinfo is None or self.occurred_at.utcoffset() is None:
            raise ValueError("occurred_at must include a timezone")
        if not isinstance(self.description, str):
            raise TypeError("description must be text")
        if self.resulting_balance is not None:
            if not isinstance(self.resulting_balance, Money):
                raise TypeError("resulting_balance must be a Money value")
            if self.resulting_balance.currency is not self.amount.currency:
                raise ValueError("resulting balance currency must match transaction currency")

    def to_dict(self) -> dict[str, Any]:
        return {
            "transaction_id": str(self.transaction_id),
            "transaction_type": self.transaction_type.value,
            "amount": {"amount": str(self.amount.amount), "currency": self.amount.currency.value},
            "occurred_at": self.occurred_at.isoformat(),
            "source_account_id": str(self.source_account_id) if self.source_account_id else None,
            "destination_account_id": str(self.destination_account_id) if self.destination_account_id else None,
            "description": self.description,
            "resulting_balance": (
                {"amount": str(self.resulting_balance.amount), "currency": self.resulting_balance.currency.value}
                if self.resulting_balance is not None else None
            ),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Transaction:
        def money(raw: dict[str, Any] | None) -> Money | None:
            if raw is None:
                return None
            return Money(Decimal(raw["amount"]), Currency[raw["currency"]])

        return cls(
            transaction_id=UUID(data["transaction_id"]),
            transaction_type=TransactionType(data["transaction_type"]),
            amount=money(data["amount"]),  # type: ignore[arg-type]
            occurred_at=datetime.fromisoformat(data["occurred_at"]),
            source_account_id=UUID(data["source_account_id"]) if data.get("source_account_id") else None,
            destination_account_id=UUID(data["destination_account_id"])
            if data.get("destination_account_id") else None,
            description=data.get("description", ""),
            resulting_balance=money(data.get("resulting_balance")),
        )
