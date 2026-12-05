"""Account abstraction and polymorphic account policies."""

from abc import ABC, abstractmethod
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID, uuid4

from .exceptions import InsufficientFundsError, InvalidAmountError, LimitExceededError
from .transaction import Transaction, TransactionType
from .value_objects import Currency, Money


class AbstractAccount(ABC):
    @property
    @abstractmethod
    def account_id(self) -> UUID: ...

    @property
    @abstractmethod
    def balance(self) -> Money: ...

    @abstractmethod
    def deposit(self, amount: Money, description: str = "") -> Transaction: ...

    @abstractmethod
    def withdraw(self, amount: Money, description: str = "") -> Transaction: ...

    @abstractmethod
    def process_transaction(self, transaction: Transaction) -> Transaction: ...


class Account(AbstractAccount):
    """Basic account; all mutable ledger state remains private."""

    account_type = "Account"

    def __init__(
        self,
        owner_id: UUID,
        currency: Currency,
        initial_balance: Money | None = None,
        account_id: UUID | None = None,
    ) -> None:
        if not isinstance(owner_id, UUID):
            raise TypeError("owner_id must be a UUID")
        if not isinstance(currency, Currency):
            raise TypeError("currency must be a Currency value")
        opening = initial_balance if initial_balance is not None else Money(Decimal("0"), currency)
        if not isinstance(opening, Money) or opening.currency is not currency:
            raise InvalidAmountError("initial balance must be Money in the account currency")
        if opening.amount < 0:
            raise InvalidAmountError("initial balance cannot be negative")
        if account_id is not None and not isinstance(account_id, UUID):
            raise TypeError("account_id must be a UUID")
        self._owner_id = owner_id
        self._currency = currency
        self._account_id = account_id or uuid4()
        self._opening_balance = opening
        self._transactions: list[Transaction] = []

    @property
    def owner_id(self) -> UUID:
        return self._owner_id

    @property
    def currency(self) -> Currency:
        return self._currency

    @property
    def account_id(self) -> UUID:
        return self._account_id

    @property
    def opening_balance(self) -> Money:
        return self._opening_balance

    @property
    def transactions(self) -> tuple[Transaction, ...]:
        return tuple(self._transactions)

    @property
    def balance(self) -> Money:
        return self.running_balance()

    def _validate_amount(self, amount: Money) -> None:
        if not isinstance(amount, Money):
            raise InvalidAmountError("amount must be a Money value")
        if amount.currency is not self.currency:
            raise InvalidAmountError("transaction currency must match account currency")
        if amount.amount <= 0:
            raise InvalidAmountError("transaction amount must be positive")

    @staticmethod
    def _validate_description(description: str) -> None:
        if not isinstance(description, str):
            raise TypeError("description must be text")

    def deposit(self, amount: Money, description: str = "") -> Transaction:
        self._validate_amount(amount)
        self._validate_description(description)
        return self.process_transaction(Transaction(
            uuid4(), TransactionType.DEPOSIT, amount, datetime.now(timezone.utc),
            destination_account_id=self.account_id, description=description,
        ))

    def withdraw(self, amount: Money, description: str = "") -> Transaction:
        self._validate_amount(amount)
        self._validate_description(description)
        if self.balance.amount < amount.amount:
            raise InsufficientFundsError("insufficient funds")
        return self.process_transaction(Transaction(
            uuid4(), TransactionType.WITHDRAWAL, amount, datetime.now(timezone.utc),
            source_account_id=self.account_id, description=description,
        ))

    def process_transaction(self, transaction: Transaction) -> Transaction:
        if not isinstance(transaction, Transaction):
            raise TypeError("transaction must be a Transaction value")
        self._validate_amount(transaction.amount)
        current = self.balance
        if transaction.transaction_type in (TransactionType.DEPOSIT, TransactionType.INTEREST):
            if transaction.destination_account_id != self.account_id:
                raise ValueError("credit must identify this account as its destination")
            resulting = current + transaction.amount
        elif transaction.transaction_type is TransactionType.WITHDRAWAL:
            if transaction.source_account_id != self.account_id:
                raise ValueError("withdrawal must identify this account as its source")
            if current.amount < transaction.amount.amount:
                raise InsufficientFundsError("insufficient funds")
            resulting = current - transaction.amount
        elif transaction.transaction_type is TransactionType.TRANSFER:
            if transaction.source_account_id == self.account_id \
                    and transaction.destination_account_id != self.account_id:
                if current.amount < transaction.amount.amount:
                    raise InsufficientFundsError("insufficient funds")
                resulting = current - transaction.amount
            elif transaction.destination_account_id == self.account_id \
                    and transaction.source_account_id != self.account_id:
                resulting = current + transaction.amount
            else:
                raise ValueError("transfer must identify this account as exactly one endpoint")
        else:
            raise ValueError("unsupported transaction type")
        if any(item.transaction_id == transaction.transaction_id for item in self._transactions):
            raise ValueError("duplicate transaction ID")
        if transaction.resulting_balance is not None and transaction.resulting_balance != resulting:
            raise ValueError("resulting balance does not match the account ledger")
        recorded = transaction if transaction.resulting_balance is not None else replace(
            transaction, resulting_balance=resulting
        )
        self._transactions.append(recorded)
        return recorded

    def running_balance(self) -> Money:
        from ..services.ledger import calculate_running_balance

        return calculate_running_balance(self.opening_balance, self.transactions, self.account_id)

    def display_balance(self) -> str:
        return f"Balance: {self.balance.amount:,.2f} {self.currency.value}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "account_id": str(self.account_id),
            "owner_id": str(self.owner_id),
            "currency": self.currency.value,
            "opening_balance": {"amount": str(self.opening_balance.amount), "currency": self.currency.value},
            "account_type": self.account_type,
            "transactions": [item.to_dict() for item in self.transactions],
        }


class SavingsAccount(Account):
    """Savings account with one compound interest credit per month."""

    account_type = "SavingsAccount"

    def __init__(self, owner_id: UUID, currency: Currency, initial_balance: Money | None = None,
                 account_id: UUID | None = None, monthly_interest_rate: Decimal = Decimal("0.005")) -> None:
        super().__init__(owner_id, currency, initial_balance, account_id)
        try:
            rate = monthly_interest_rate if isinstance(monthly_interest_rate, Decimal) else Decimal(str(monthly_interest_rate))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ValueError("monthly_interest_rate must be a decimal between 0 and 1") from exc
        if not rate.is_finite() or not Decimal("0") <= rate <= Decimal("1"):
            raise ValueError("monthly_interest_rate must be between 0 and 1")
        self._monthly_interest_rate = rate

    @property
    def monthly_interest_rate(self) -> Decimal:
        return self._monthly_interest_rate

    def monthly_update(self, as_of: datetime | None = None) -> Transaction | None:
        from ..services.interest import calculate_monthly_interest

        effective = as_of or datetime.now(timezone.utc)
        if effective.tzinfo is None or effective.utcoffset() is None:
            raise ValueError("as_of must include a timezone")
        if any(t.transaction_type is TransactionType.INTEREST
               and (t.occurred_at.year, t.occurred_at.month) == (effective.year, effective.month)
               for t in self.transactions):
            raise ValueError("monthly interest has already been applied for this month")
        interest = calculate_monthly_interest(self.balance.amount, self.monthly_interest_rate)
        if interest <= 0:
            return None
        return self.process_transaction(Transaction(
            uuid4(), TransactionType.INTEREST, Money(interest, self.currency), effective,
            destination_account_id=self.account_id,
            description=f"Monthly interest at {self.monthly_interest_rate}",
        ))

    def to_dict(self) -> dict[str, Any]:
        data = super().to_dict()
        data["monthly_interest_rate"] = str(self.monthly_interest_rate)
        return data


class CheckingAccount(Account):
    """Checking account with a per-transaction withdrawal cap."""

    account_type = "CheckingAccount"

    def __init__(self, owner_id: UUID, currency: Currency, initial_balance: Money | None = None,
                 account_id: UUID | None = None, withdrawal_limit: Money | None = None) -> None:
        super().__init__(owner_id, currency, initial_balance, account_id)
        limit = withdrawal_limit or Money(Decimal("1000"), currency)
        if not isinstance(limit, Money) or limit.currency is not currency or limit.amount <= 0:
            raise InvalidAmountError("withdrawal_limit must be positive Money in the account currency")
        self._withdrawal_limit = limit

    @property
    def withdrawal_limit(self) -> Money:
        return self._withdrawal_limit

    def withdraw(self, amount: Money, description: str = "") -> Transaction:
        self._validate_amount(amount)
        if amount.amount > self.withdrawal_limit.amount:
            raise LimitExceededError("withdrawal exceeds the per-transaction limit")
        return super().withdraw(amount, description)

    def process_transaction(self, transaction: Transaction) -> Transaction:
        if not isinstance(transaction, Transaction):
            raise TypeError("transaction must be a Transaction value")
        if (transaction.transaction_type is TransactionType.WITHDRAWAL
                or (transaction.transaction_type is TransactionType.TRANSFER
                    and transaction.source_account_id == self.account_id)) \
                and transaction.amount.amount > self.withdrawal_limit.amount:
            raise LimitExceededError("withdrawal exceeds the per-transaction limit")
        return super().process_transaction(transaction)

    def to_dict(self) -> dict[str, Any]:
        data = super().to_dict()
        data["withdrawal_limit"] = {"amount": str(self.withdrawal_limit.amount),
                                     "currency": self.withdrawal_limit.currency.value}
        return data


def account_from_dict(data: dict[str, Any]) -> Account:
    currency = Currency[data["currency"]]
    opening = Money(Decimal(data["opening_balance"]["amount"]), currency)
    owner_id, account_id = UUID(data["owner_id"]), UUID(data["account_id"])
    kind = data["account_type"]
    if kind == "SavingsAccount":
        account: Account = SavingsAccount(owner_id, currency, opening, account_id,
                                          Decimal(data["monthly_interest_rate"]))
    elif kind == "CheckingAccount":
        raw_limit = data["withdrawal_limit"]
        account = CheckingAccount(owner_id, currency, opening, account_id,
                                  Money(Decimal(raw_limit["amount"]), Currency[raw_limit["currency"]]))
    elif kind == "Account":
        account = Account(owner_id, currency, opening, account_id)
    else:
        raise ValueError(f"unknown account type: {kind}")
    for raw in data["transactions"]:
        account.process_transaction(Transaction.from_dict(raw))
    return account
