import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime, timezone
from decimal import Decimal
from banking_system.domain.account import CheckingAccount, SavingsAccount
from banking_system.domain.bank import Bank
from banking_system.domain.customer import Customer
from banking_system.domain.exceptions import PersistenceError
from banking_system.domain.value_objects import Currency, Money

class Stage3Tests(unittest.TestCase):
    def test_bank_json_save_load_round_trip_preserves_subclasses_and_ledger(self):
        bank = Bank("Round Trip Bank")
        customer = Customer("B. Customer", "b@example.com", plan="premium", subscription="active")
        savings = SavingsAccount(
            customer.customer_id, Currency.GBP,
            Money(Decimal("200"), Currency.GBP),
            monthly_interest_rate=Decimal("0.02"),
        )
        checking = CheckingAccount(
            customer.customer_id, Currency.USD,
            Money(Decimal("100"), Currency.USD),
            withdrawal_limit=Money(Decimal("80"), Currency.USD),
        )
        bank.register_customer(customer)
        bank.register_account(savings)
        bank.register_account(checking)
        savings.monthly_update(datetime(2026, 3, 31, tzinfo=timezone.utc))
        checking.deposit(Money(Decimal("25"), Currency.USD), "cash deposit")

        with TemporaryDirectory() as folder:
            path = Path(folder) / "bank.json"
            bank.save(path)
            restored = Bank.load(path)

        self.assertEqual(restored.name, bank.name)
        restored_savings = next(a for a in restored.accounts if isinstance(a, SavingsAccount))
        restored_checking = next(a for a in restored.accounts if isinstance(a, CheckingAccount))
        self.assertEqual(restored_savings.monthly_interest_rate, Decimal("0.02"))
        self.assertEqual(restored_savings.balance, savings.balance)
        self.assertEqual(restored_checking.withdrawal_limit, checking.withdrawal_limit)
        self.assertEqual(restored_checking.transactions, checking.transactions)
        self.assertEqual(restored.customers[0].account_ids, customer.account_ids)
        self.assertEqual(restored.customers[0].plan, "premium")
        self.assertEqual(restored.customers[0].subscription, "active")

    def test_persistence_handles_missing_and_corrupt_files(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "bank.json"
            self.assertEqual(Bank.load(path, default_name="New Bank").name, "New Bank")
            path.write_text("{not-json", encoding="utf-8")
            with self.assertRaises(PersistenceError):
                Bank.load(path)
