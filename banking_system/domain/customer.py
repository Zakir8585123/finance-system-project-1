"""Customer entity and subscription/account association."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid4


@dataclass(slots=True)
class Customer:
    name: str
    email: str
    customer_id: UUID = field(default_factory=uuid4)
    plan: str = "standard"
    subscription: str = "active"
    _account_ids: set[UUID] = field(default_factory=set, repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("customer name is required")
        if not isinstance(self.email, str) or "@" not in self.email:
            raise ValueError("email must contain '@'")
        if not isinstance(self.plan, str) or not self.plan.strip():
            raise ValueError("customer plan is required")
        if not isinstance(self.subscription, str) or not self.subscription.strip():
            raise ValueError("subscription status is required")

    @property
    def account_ids(self) -> frozenset[UUID]:
        return frozenset(self._account_ids)

    def to_dict(self) -> dict[str, Any]:
        return {
            "customer_id": str(self.customer_id),
            "name": self.name,
            "email": self.email,
            "plan": self.plan,
            "subscription": self.subscription,
            "account_ids": [str(account_id) for account_id in sorted(self._account_ids, key=str)],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Customer:
        customer = cls(
            name=data["name"],
            email=data["email"],
            customer_id=UUID(data["customer_id"]),
            plan=data.get("plan", "standard"),
            subscription=data.get("subscription", "active"),
        )
        customer._account_ids.update(UUID(item) for item in data.get("account_ids", []))
        return customer
