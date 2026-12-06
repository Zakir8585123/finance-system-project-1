"""Parameterized rules for suspicious activity review (not a fraud verdict)."""

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from types import MappingProxyType
from typing import Iterable, Mapping
from uuid import UUID

from ..domain.account import Account
from ..domain.transaction import Transaction, TransactionType
from ..domain.value_objects import Currency


@dataclass(frozen=True, slots=True)
class FraudRuleConfig:
    large_withdrawal_thresholds: Mapping[Currency, Decimal]
    frequency_window: timedelta = timedelta(minutes=10)
    max_withdrawals_in_window: int = 3

    def __post_init__(self) -> None:
        normalized: dict[Currency, Decimal] = {}
        for currency, threshold in self.large_withdrawal_thresholds.items():
            if not isinstance(currency, Currency):
                raise TypeError("fraud thresholds must use Currency keys")
            value = threshold if isinstance(threshold, Decimal) else Decimal(str(threshold))
            if not value.is_finite() or value <= 0:
                raise ValueError("large withdrawal thresholds must be positive finite amounts")
            normalized[currency] = value
        if self.frequency_window <= timedelta(0):
            raise ValueError("frequency_window must be positive")
        if not isinstance(self.max_withdrawals_in_window, int) or self.max_withdrawals_in_window < 1:
            raise ValueError("max_withdrawals_in_window must be a positive integer")
        object.__setattr__(self, "large_withdrawal_thresholds", MappingProxyType(normalized))


@dataclass(frozen=True, slots=True)
class FraudAlert:
    account_id: UUID
    rule: str
    transaction_ids: tuple[UUID, ...]
    explanation: str


def detect_suspicious_activity(accounts: Iterable[Account] | object, rules: FraudRuleConfig) -> tuple[FraudAlert, ...]:
    """Accept either an account iterable or a Bank exposing ``accounts``."""

    if hasattr(accounts, "accounts"):
        accounts = accounts.accounts
    alerts: list[FraudAlert] = []
    for account in accounts:
        withdrawals = sorted(
            (item for item in account.transactions if item.transaction_type is TransactionType.WITHDRAWAL),
            key=lambda item: item.occurred_at,
        )
        threshold = rules.large_withdrawal_thresholds.get(account.currency)
        if threshold is not None:
            for transaction in withdrawals:
                if transaction.amount.amount > threshold:
                    alerts.append(FraudAlert(
                        account.account_id, "large_withdrawal", (transaction.transaction_id,),
                        f"Withdrawal {transaction.amount.amount} {account.currency.value} exceeds configured threshold {threshold}.",
                    ))
        left = 0
        alert_active = False
        for right, transaction in enumerate(withdrawals):
            while transaction.occurred_at - withdrawals[left].occurred_at > rules.frequency_window:
                left += 1
                alert_active = False
            count = right - left + 1
            if count > rules.max_withdrawals_in_window and not alert_active:
                selected = withdrawals[left:right + 1]
                alerts.append(FraudAlert(
                    account.account_id, "frequent_withdrawals",
                    tuple(item.transaction_id for item in selected),
                    f"{len(selected)} withdrawals occurred within {rules.frequency_window}; configured maximum is {rules.max_withdrawals_in_window}.",
                ))
                alert_active = True
            elif count <= rules.max_withdrawals_in_window:
                alert_active = False
    return tuple(alerts)
