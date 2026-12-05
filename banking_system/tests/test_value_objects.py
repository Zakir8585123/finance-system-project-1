import unittest
from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4
from banking_system.domain.transaction import Transaction, TransactionType
from banking_system.domain.value_objects import Currency, Money

class MoneyTests(unittest.TestCase):
    def test_adds_and_subtracts_same_currency(self):
        first = Money(Decimal("12.50"), Currency.USD)
        second = Money(Decimal("2.25"), Currency.USD)

        self.assertEqual(first + second, Money(Decimal("14.75"), Currency.USD))
        self.assertEqual(first - second, Money(Decimal("10.25"), Currency.USD))

    def test_normalizes_integer_input_to_decimal(self):
        self.assertEqual(Money(5, Currency.EUR).amount, Decimal("5"))

    def test_rejects_arithmetic_with_a_different_currency(self):
        dollars = Money(Decimal("10"), Currency.USD)
        euros = Money(Decimal("10"), Currency.EUR)

        with self.assertRaisesRegex(ValueError, "different currencies"):
            _ = dollars + euros
        with self.assertRaisesRegex(ValueError, "different currencies"):
            _ = dollars - euros

    def test_rejects_non_finite_amount(self):
        with self.assertRaisesRegex(ValueError, "finite"):
            Money(Decimal("NaN"), Currency.USD)

    def test_money_is_immutable(self):
        money = Money(Decimal("3"), Currency.GBP)

        with self.assertRaises(FrozenInstanceError):
            money.amount = Decimal("4")

class TransactionTests(unittest.TestCase):
    def make_transaction(self, *, amount=Decimal("25"), occurred_at=None):
        return Transaction(
            transaction_id=uuid4(),
            transaction_type=TransactionType.DEPOSIT,
            amount=Money(amount, Currency.TRY),
            occurred_at=occurred_at or datetime(2026, 1, 2, tzinfo=timezone.utc),
        )

    def test_accepts_positive_amount_and_timezone_aware_time(self):
        transaction = self.make_transaction()

        self.assertEqual(transaction.amount.amount, Decimal("25"))
        self.assertEqual(transaction.occurred_at.tzinfo, timezone.utc)

    def test_rejects_zero_or_negative_amount(self):
        for amount in (Decimal("0"), Decimal("-1")):
            with self.subTest(amount=amount):
                with self.assertRaisesRegex(ValueError, "must be positive"):
                    self.make_transaction(amount=amount)

    def test_rejects_naive_timestamp(self):
        with self.assertRaisesRegex(ValueError, "timezone"):
            self.make_transaction(occurred_at=datetime(2026, 1, 2))

    def test_transaction_is_immutable(self):
        transaction = self.make_transaction()

        with self.assertRaises(FrozenInstanceError):
            transaction.description = "changed"

    def test_transaction_dict_round_trip(self):
        transaction = self.make_transaction()

        self.assertEqual(Transaction.from_dict(transaction.to_dict()), transaction)
