"""Bank aggregate: entity registration plus service coordination."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import InvalidOperation
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from .account import Account, CheckingAccount, account_from_dict
from .customer import Customer
from .exceptions import InsufficientFundsError, LimitExceededError, PersistenceError
from .transaction import Transaction, TransactionType
from .value_objects import Money
from ..services.analytics import top_accounts_by_volume
from ..services.ledger import MonthlySummary, filter_transactions, render_monthly_report, summarize_month
from ..storage.json_store import JSONStore


@dataclass(slots=True)
class Bank:
    name: str
    _customers: dict[UUID, Customer] = field(default_factory=dict, repr=False)
    _accounts: dict[UUID, Account] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("bank name is required")

    @property
    def customers(self) -> tuple[Customer, ...]:
        return tuple(self._customers.values())

    @property
    def accounts(self) -> tuple[Account, ...]:
        return tuple(self._accounts.values())

    def register_customer(self, customer: Customer) -> None:
        if not isinstance(customer, Customer):
            raise TypeError("customer must be a Customer")
        if customer.customer_id in self._customers:
            raise ValueError("customer is already registered")
        self._customers[customer.customer_id] = customer

    def register_account(self, account: Account) -> None:
        if not isinstance(account, Account):
            raise TypeError("account must be an Account")
        if account.account_id in self._accounts:
            raise ValueError("account is already registered")
        customer = self._customers.get(account.owner_id)
        if customer is None:
            raise ValueError("account owner must be a registered customer")
        self._accounts[account.account_id] = account
        customer._account_ids.add(account.account_id)

    def update_customer(self, customer_id: UUID, *, name: str, email: str) -> Customer:
        customer = self._customers.get(customer_id)
        if customer is None:
            raise KeyError("customer was not found")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("customer name is required")
        if not isinstance(email, str) or "@" not in email:
            raise ValueError("email must contain '@'")
        customer.name, customer.email = name.strip(), email.strip()
        return customer

    def remove_account(self, account_id: UUID) -> None:
        account = self._accounts.pop(account_id, None)
        if account is None:
            raise KeyError("account was not found")
        owner = self._customers.get(account.owner_id)
        if owner is not None:
            owner._account_ids.discard(account_id)

    def transfer(
        self, source_account_id: UUID, destination_account_id: UUID,
        amount: Money, description: str = "",
    ) -> tuple[Transaction, Transaction]:
        """Transfer same-currency funds and append one matching ledger leg per account."""
        source = self._accounts.get(source_account_id)
        destination = self._accounts.get(destination_account_id)
        if source is None:
            raise KeyError("source account was not found")
        if destination is None:
            raise KeyError("destination account was not found")
        if source is destination:
            raise ValueError("Choose two different accounts for a transfer.")
        if source.currency is not destination.currency:
            raise ValueError("Both accounts must use the same currency for this demo transfer.")

        source._validate_amount(amount)
        destination._validate_amount(amount)
        source._validate_description(description)
        if source.balance.amount < amount.amount:
            raise InsufficientFundsError("insufficient funds")
        if isinstance(source, CheckingAccount) and amount.amount > source.withdrawal_limit.amount:
            raise LimitExceededError("withdrawal exceeds the per-transaction limit")

        event = Transaction(
            uuid4(), TransactionType.TRANSFER, amount, datetime.now(timezone.utc),
            source_account_id=source.account_id,
            destination_account_id=destination.account_id,
            description=description or f"Transfer to account {str(destination.account_id)[:8]}",
        )
        debit = source.process_transaction(event)
        credit = destination.process_transaction(event)
        return debit, credit

    def transaction_history(self) -> tuple[Transaction, ...]:
        # A transfer is recorded in both account ledgers, but is one bank event.
        unique = {
            transaction.transaction_id: transaction
            for account in self.accounts for transaction in account.transactions
        }
        return tuple(sorted(unique.values(), key=lambda item: item.occurred_at))

    def search_transactions(
        self, *, start_date: datetime | None = None, end_date: datetime | None = None,
        transaction_type: TransactionType | None = None, min_amount: Money | None = None,
        max_amount: Money | None = None, account_id: UUID | None = None,
    ) -> tuple[Transaction, ...]:
        return filter_transactions(
            self.transaction_history(), start_date=start_date, end_date=end_date,
            transaction_type=transaction_type, min_amount=min_amount,
            max_amount=max_amount, account_id=account_id,
        )

    def monthly_summary(self, year: int, month: int) -> tuple[MonthlySummary, ...]:
        return summarize_month(self.transaction_history(), year, month)

    def monthly_report(self, year: int, month: int) -> str:
        return render_monthly_report(self.name, self.monthly_summary(year, month), year, month)

    def top_accounts_by_transaction_volume(self, limit: int = 3) -> tuple[tuple[Account, int], ...]:
        return top_accounts_by_volume(self.accounts, limit)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "name": self.name,
            "customers": [customer.to_dict() for customer in self.customers],
            "accounts": [account.to_dict() for account in self.accounts],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Bank:
        try:
            if data.get("schema_version") != 1:
                raise ValueError("unsupported or malformed bank data")
            bank = cls(data["name"])
            for item in data["customers"]:
                bank.register_customer(Customer.from_dict(item))
            for item in data["accounts"]:
                bank.register_account(account_from_dict(item))
            return bank
        except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
            raise PersistenceError(f"bank data is invalid: {exc}") from exc

    def save(self, path: str | Path) -> None:
        JSONStore().write(path, self.to_dict())

    @classmethod
    def load(cls, path: str | Path, default_name: str = "Bank") -> Bank:
        data = JSONStore().read(path)
        return cls(default_name) if data is None else cls.from_dict(data)
