"""Ledger iteration, filtering, and periodic summary calculations."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Iterable
from uuid import UUID

from ..domain.transaction import Transaction, TransactionType
from ..domain.value_objects import Currency, Money


@dataclass(frozen=True, slots=True)
class MonthlySummary:
    year: int
    month: int
    currency: Currency
    deposits: Money
    withdrawals: Money
    transaction_count: int

    @property
    def net(self) -> Money:
        return self.deposits - self.withdrawals


def calculate_running_balance(
    opening: Money, transactions: Iterable[Transaction], account_id: UUID | None = None,
) -> Money:
    """Recompute from the opening value by iterating every ledger record."""

    current = opening
    for transaction in transactions:
        if transaction.transaction_type in (TransactionType.DEPOSIT, TransactionType.INTEREST):
            current = current + transaction.amount
        elif transaction.transaction_type is TransactionType.WITHDRAWAL:
            current = current - transaction.amount
        elif transaction.transaction_type is TransactionType.TRANSFER:
            if account_id is None:
                raise ValueError("account_id is required to calculate a transfer balance")
            if transaction.source_account_id == account_id:
                current = current - transaction.amount
            elif transaction.destination_account_id == account_id:
                current = current + transaction.amount
    return current


def filter_transactions(
    transactions: Iterable[Transaction], *, start_date: datetime | None = None,
    end_date: datetime | None = None, transaction_type: TransactionType | None = None,
    min_amount: Money | None = None, max_amount: Money | None = None,
    account_id: UUID | None = None,
) -> tuple[Transaction, ...]:
    """Filter by inclusive dates, type, amount interval, and optional account."""

    for label, bound in (("start_date", start_date), ("end_date", end_date)):
        if bound is not None and (not isinstance(bound, datetime) or bound.tzinfo is None or bound.utcoffset() is None):
            raise ValueError(f"{label} must be a timezone-aware datetime")
    if start_date and end_date and start_date > end_date:
        raise ValueError("start_date must not be after end_date")
    if transaction_type is not None and not isinstance(transaction_type, TransactionType):
        raise TypeError("transaction_type must be a TransactionType value")
    for label, bound in (("min_amount", min_amount), ("max_amount", max_amount)):
        if bound is not None and not isinstance(bound, Money):
            raise TypeError(f"{label} must be a Money value")
        if bound is not None and bound.amount < 0:
            raise ValueError(f"{label} cannot be negative")
    if min_amount and max_amount and min_amount.currency is not max_amount.currency:
        raise ValueError("amount bounds must use the same currency")
    if min_amount and max_amount and min_amount.amount > max_amount.amount:
        raise ValueError("min_amount must not exceed max_amount")
    if account_id is not None and not isinstance(account_id, UUID):
        raise TypeError("account_id must be a UUID")

    currency = (min_amount or max_amount).currency if min_amount or max_amount else None
    result = []
    for transaction in sorted(transactions, key=lambda item: item.occurred_at):
        if start_date and transaction.occurred_at < start_date:
            continue
        if end_date and transaction.occurred_at > end_date:
            continue
        if transaction_type and transaction.transaction_type is not transaction_type:
            continue
        if currency is not None:
            if transaction.amount.currency is not currency:
                continue
            if min_amount and transaction.amount.amount < min_amount.amount:
                continue
            if max_amount and transaction.amount.amount > max_amount.amount:
                continue
        if account_id and account_id not in (transaction.source_account_id, transaction.destination_account_id):
            continue
        result.append(transaction)
    return tuple(result)


def summarize_month(transactions: Iterable[Transaction], year: int, month: int) -> tuple[MonthlySummary, ...]:
    if not isinstance(year, int) or not 1 <= year <= 9999:
        raise ValueError("year must be between 1 and 9999")
    if not isinstance(month, int) or not 1 <= month <= 12:
        raise ValueError("month must be between 1 and 12")
    totals: dict[Currency, tuple[Decimal, Decimal, int]] = {}
    seen_transaction_ids: set[UUID] = set()
    for transaction in transactions:
        moment = transaction.occurred_at
        if (moment.year, moment.month) != (year, month):
            continue
        if transaction.transaction_id in seen_transaction_ids:
            continue
        seen_transaction_ids.add(transaction.transaction_id)
        deposits, withdrawals, count = totals.get(transaction.amount.currency, (Decimal("0"), Decimal("0"), 0))
        if transaction.transaction_type in (TransactionType.DEPOSIT, TransactionType.INTEREST):
            deposits += transaction.amount.amount
        elif transaction.transaction_type is TransactionType.WITHDRAWAL:
            withdrawals += transaction.amount.amount
        elif transaction.transaction_type is TransactionType.TRANSFER:
            if transaction.destination_account_id is not None:
                deposits += transaction.amount.amount
            if transaction.source_account_id is not None:
                withdrawals += transaction.amount.amount
        totals[transaction.amount.currency] = deposits, withdrawals, count + 1
    return tuple(
        MonthlySummary(year, month, currency, Money(deposits, currency), Money(withdrawals, currency), count)
        for currency, (deposits, withdrawals, count) in sorted(totals.items(), key=lambda item: item[0].value)
    )


def render_monthly_report(bank_name: str, summaries: tuple[MonthlySummary, ...], year: int, month: int) -> str:
    lines = [f"{bank_name} - Monthly Summary - {year:04d}-{month:02d}"]
    if not summaries:
        lines.append("No transactions recorded.")
    for item in summaries:
        lines.append(
            f"{item.currency.value}: deposits {item.deposits.amount:,.2f}; "
            f"withdrawals {item.withdrawals.amount:,.2f}; net {item.net.amount:,.2f}; "
            f"transactions {item.transaction_count}"
        )
    return "\n".join(lines)
