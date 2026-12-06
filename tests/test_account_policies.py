import unittest
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4
from banking_system.domain.account import CheckingAccount, SavingsAccount
from banking_system.domain.exceptions import InsufficientFundsError, LimitExceededError
from banking_system.domain.value_objects import Currency, Money

class Stage3Tests(unittest.TestCase):
    def test_savings_account_compounds_monthly_interest_once_per_month(self):
        savings = SavingsAccount(
            owner_id=uuid4(),
            currency=Currency.USD,
            initial_balance=Money(Decimal("100.00"), Currency.USD),
            monthly_interest_rate=Decimal("0.01"),
        )

        first = savings.monthly_update(datetime(2026, 1, 31, tzinfo=timezone.utc))
        second = savings.monthly_update(datetime(2026, 2, 28, tzinfo=timezone.utc))

        self.assertEqual(first.amount, Money(Decimal("1.00"), Currency.USD))
        self.assertEqual(second.amount, Money(Decimal("1.01"), Currency.USD))
        self.assertEqual(savings.balance, Money(Decimal("102.01"), Currency.USD))
        with self.assertRaisesRegex(ValueError, "already been applied"):
            savings.monthly_update(datetime(2026, 2, 10, tzinfo=timezone.utc))

    def test_checking_account_enforces_its_withdrawal_limit(self):
        checking = CheckingAccount(
            owner_id=uuid4(), currency=Currency.EUR,
            initial_balance=Money(Decimal("100"), Currency.EUR),
            withdrawal_limit=Money(Decimal("50"), Currency.EUR),
        )

        with self.assertRaises(LimitExceededError):
            checking.withdraw(Money(Decimal("51"), Currency.EUR))
        self.assertEqual(checking.balance, Money(Decimal("100"), Currency.EUR))
        checking.withdraw(Money(Decimal("50"), Currency.EUR))
        self.assertEqual(checking.balance, Money(Decimal("50"), Currency.EUR))

        low_funds = CheckingAccount(
            owner_id=uuid4(), currency=Currency.EUR,
            initial_balance=Money(Decimal("20"), Currency.EUR),
            withdrawal_limit=Money(Decimal("50"), Currency.EUR),
        )
        with self.assertRaises(InsufficientFundsError):
            low_funds.withdraw(Money(Decimal("30"), Currency.EUR))
