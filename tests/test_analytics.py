import unittest
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4
from banking_system.domain.account import Account
from banking_system.domain.bank import Bank
from banking_system.domain.customer import Customer
from banking_system.domain.transaction import Transaction, TransactionType
from banking_system.domain.value_objects import Currency, Money
from banking_system.services.fraud import FraudRuleConfig, detect_suspicious_activity

class Stage3Tests(unittest.TestCase):
    def test_fraud_rules_flag_large_and_frequent_withdrawals(self):
        bank = Bank("Review Bank")
        customer = Customer("C. Customer", "c@example.com")
        account = Account(
            customer.customer_id, Currency.USD,
            Money(Decimal("1000"), Currency.USD),
        )
        bank.register_customer(customer)
        bank.register_account(account)
        for minute, amount in enumerate((Decimal("150"), Decimal("25"), Decimal("20"))):
            account.process_transaction(Transaction(
                uuid4(), TransactionType.WITHDRAWAL, Money(amount, Currency.USD),
                datetime(2026, 4, 1, 12, minute, tzinfo=timezone.utc),
                source_account_id=account.account_id,
            ))

        alerts = detect_suspicious_activity(
            bank,
            FraudRuleConfig(
                large_withdrawal_thresholds={Currency.USD: Decimal("100")},
                max_withdrawals_in_window=2,
            ),
        )

        self.assertEqual({alert.rule for alert in alerts}, {"large_withdrawal", "frequent_withdrawals"})

    def test_top_accounts_are_ranked_by_transaction_volume(self):
        bank = Bank("Analytics Bank")
        customers = [Customer(f"Customer {i}", f"c{i}@example.com") for i in range(2)]
        accounts = [Account(c.customer_id, Currency.USD) for c in customers]
        for customer, account in zip(customers, accounts):
            bank.register_customer(customer)
            bank.register_account(account)
        accounts[0].deposit(Money(Decimal("1"), Currency.USD))
        accounts[1].deposit(Money(Decimal("1"), Currency.USD))
        accounts[1].deposit(Money(Decimal("1"), Currency.USD))

        ranking = bank.top_accounts_by_transaction_volume()

        self.assertEqual(ranking[0], (accounts[1], 2))
        self.assertEqual(ranking[1], (accounts[0], 1))
