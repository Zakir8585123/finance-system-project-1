import unittest
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4
from banking_system.domain.account import AbstractAccount, Account, CheckingAccount
from banking_system.domain.bank import Bank
from banking_system.domain.customer import Customer
from banking_system.domain.transaction import Transaction, TransactionType
from banking_system.domain.value_objects import Currency, Money

class AccountAndBankTests(unittest.TestCase):
    def test_account_implements_abstract_account_contract(self):
        account = Account(owner_id=uuid4(), currency=Currency.USD)

        self.assertIsInstance(account, AbstractAccount)
        self.assertIsNotNone(account.account_id)

    def test_deposit_withdrawal_and_running_balance(self):
        account = Account(
            owner_id=uuid4(),
            currency=Currency.USD,
            initial_balance=Money(Decimal("100"), Currency.USD),
        )

        deposit = account.deposit(Money(Decimal("25"), Currency.USD), "payroll")
        withdrawal = account.withdraw(Money(Decimal("10"), Currency.USD), "cash")

        self.assertEqual(account.balance, Money(Decimal("115"), Currency.USD))
        self.assertEqual(account.running_balance(), account.balance)
        self.assertEqual(account.transactions, (deposit, withdrawal))
        self.assertEqual(deposit.resulting_balance, Money(Decimal("125"), Currency.USD))
        self.assertEqual(withdrawal.resulting_balance, Money(Decimal("115"), Currency.USD))
        self.assertIn("115.00 USD", account.display_balance())

    def test_account_rejects_invalid_currency_amount_and_overdraft(self):
        account = Account(
            owner_id=uuid4(), currency=Currency.USD,
            initial_balance=Money(Decimal("5"), Currency.USD),
        )

        with self.assertRaisesRegex(ValueError, "positive"):
            account.deposit(Money(Decimal("0"), Currency.USD))
        with self.assertRaisesRegex(ValueError, "currency"):
            account.deposit(Money(Decimal("1"), Currency.EUR))
        with self.assertRaisesRegex(ValueError, "insufficient funds"):
            account.withdraw(Money(Decimal("6"), Currency.USD))

    def test_account_transaction_history_is_a_snapshot(self):
        account = Account(owner_id=uuid4(), currency=Currency.USD)
        snapshot = account.transactions
        account.deposit(Money(Decimal("1"), Currency.USD))

        self.assertEqual(snapshot, ())
        self.assertEqual(len(account.transactions), 1)

    def test_customer_validates_name_and_email(self):
        with self.assertRaisesRegex(ValueError, "name"):
            Customer("  ", "user@example.com")
        with self.assertRaisesRegex(ValueError, "email"):
            Customer("A. Customer", "not-an-email")

    def test_bank_registers_customer_and_owned_account(self):
        bank = Bank("Example Bank")
        customer = Customer("A. Customer", "a@example.com")
        account = Account(owner_id=customer.customer_id, currency=Currency.EUR)

        bank.register_customer(customer)
        bank.register_account(account)

        self.assertEqual(bank.customers, (customer,))
        self.assertEqual(bank.accounts, (account,))
        self.assertIn(account.account_id, customer.account_ids)

    def test_bank_rejects_account_for_unregistered_customer(self):
        bank = Bank("Example Bank")
        account = Account(owner_id=uuid4(), currency=Currency.USD)

        with self.assertRaisesRegex(ValueError, "registered customer"):
            bank.register_account(account)

    def test_bank_rejects_duplicate_customer_registration(self):
        bank = Bank("Example Bank")
        customer = Customer("A. Customer", "a@example.com")
        bank.register_customer(customer)

        with self.assertRaisesRegex(ValueError, "already registered"):
            bank.register_customer(customer)

    def test_transfer_updates_both_ledgers_and_monthly_summary_once(self):
        bank = Bank("Transfer Test Bank")
        customer = Customer("Transfer User", "transfer@example.com")
        source = CheckingAccount(
            customer.customer_id, Currency.USD,
            initial_balance=Money(Decimal("500"), Currency.USD),
            withdrawal_limit=Money(Decimal("200"), Currency.USD),
        )
        destination = Account(
            customer.customer_id, Currency.USD,
            initial_balance=Money(Decimal("25"), Currency.USD),
        )
        bank.register_customer(customer)
        bank.register_account(source)
        bank.register_account(destination)

        debit, credit = bank.transfer(
            source.account_id, destination.account_id,
            Money(Decimal("75"), Currency.USD), "rent split",
        )

        self.assertEqual(source.balance, Money(Decimal("425"), Currency.USD))
        self.assertEqual(destination.balance, Money(Decimal("100"), Currency.USD))
        self.assertEqual(debit.transaction_id, credit.transaction_id)
        self.assertEqual(debit.resulting_balance, source.balance)
        self.assertEqual(credit.resulting_balance, destination.balance)
        self.assertEqual(len(bank.transaction_history()), 1)
        summary, = bank.monthly_summary(debit.occurred_at.year, debit.occurred_at.month)
        self.assertEqual(summary.deposits, Money(Decimal("75"), Currency.USD))
        self.assertEqual(summary.withdrawals, Money(Decimal("75"), Currency.USD))
        self.assertEqual(summary.transaction_count, 1)

    def test_transfer_rejects_incompatible_accounts_without_changing_balances(self):
        bank = Bank("Transfer Test Bank")
        customer = Customer("Transfer User", "transfer@example.com")
        source = Account(customer.customer_id, Currency.USD, Money(Decimal("100"), Currency.USD))
        destination = Account(customer.customer_id, Currency.EUR)
        same_currency_destination = Account(customer.customer_id, Currency.USD)
        bank.register_customer(customer)
        bank.register_account(source)
        bank.register_account(destination)
        bank.register_account(same_currency_destination)

        with self.assertRaisesRegex(ValueError, "same currency"):
            bank.transfer(source.account_id, destination.account_id, Money(Decimal("10"), Currency.USD))
        with self.assertRaisesRegex(ValueError, "different accounts"):
            bank.transfer(source.account_id, source.account_id, Money(Decimal("10"), Currency.USD))
        with self.assertRaisesRegex(ValueError, "insufficient funds"):
            bank.transfer(source.account_id, same_currency_destination.account_id,
                          Money(Decimal("101"), Currency.USD))
        self.assertEqual(source.balance, Money(Decimal("100"), Currency.USD))
        self.assertEqual(source.transactions, ())

    def test_checking_withdrawal_limit_also_applies_to_transfers(self):
        bank = Bank("Transfer Test Bank")
        customer = Customer("Transfer User", "transfer@example.com")
        source = CheckingAccount(
            customer.customer_id, Currency.USD,
            initial_balance=Money(Decimal("500"), Currency.USD),
            withdrawal_limit=Money(Decimal("50"), Currency.USD),
        )
        destination = Account(customer.customer_id, Currency.USD)
        bank.register_customer(customer)
        bank.register_account(source)
        bank.register_account(destination)

        with self.assertRaisesRegex(ValueError, "limit"):
            bank.transfer(source.account_id, destination.account_id, Money(Decimal("51"), Currency.USD))
        self.assertEqual(source.balance, Money(Decimal("500"), Currency.USD))

    def test_search_filters_by_date_type_amount_and_account(self):
        bank = Bank("Example Bank")
        customer = Customer("A. Customer", "a@example.com")
        account = Account(owner_id=customer.customer_id, currency=Currency.USD)
        bank.register_customer(customer)
        bank.register_account(account)
        deposit = Transaction(
            uuid4(), TransactionType.DEPOSIT,
            Money(Decimal("50"), Currency.USD),
            datetime(2026, 4, 10, tzinfo=timezone.utc),
            destination_account_id=account.account_id,
        )
        withdrawal = Transaction(
            uuid4(), TransactionType.WITHDRAWAL,
            Money(Decimal("20"), Currency.USD),
            datetime(2026, 4, 11, tzinfo=timezone.utc),
            source_account_id=account.account_id,
        )
        account.process_transaction(deposit)
        account.process_transaction(withdrawal)

        found = bank.search_transactions(
            start_date=datetime(2026, 4, 10, tzinfo=timezone.utc),
            end_date=datetime(2026, 4, 10, 23, 59, tzinfo=timezone.utc),
            transaction_type=TransactionType.DEPOSIT,
            min_amount=Money(Decimal("40"), Currency.USD),
            max_amount=Money(Decimal("60"), Currency.USD),
            account_id=account.account_id,
        )

        self.assertEqual(found, (account.transactions[0],))

    def test_search_returns_empty_tuple_when_no_records_match(self):
        self.assertEqual(
            Bank("Empty Bank").search_transactions(transaction_type=TransactionType.WITHDRAWAL),
            (),
        )

    def test_search_rejects_inverted_amount_range(self):
        bank = Bank("Example Bank")

        with self.assertRaisesRegex(ValueError, "min_amount"):
            bank.search_transactions(
                min_amount=Money(Decimal("10"), Currency.USD),
                max_amount=Money(Decimal("5"), Currency.USD),
            )

    def test_monthly_report_summarizes_by_currency(self):
        bank = Bank("Example Bank")
        customer = Customer("A. Customer", "a@example.com")
        account = Account(owner_id=customer.customer_id, currency=Currency.EUR)
        bank.register_customer(customer)
        bank.register_account(account)
        account.process_transaction(Transaction(
            uuid4(), TransactionType.DEPOSIT, Money(Decimal("120"), Currency.EUR),
            datetime(2026, 5, 5, tzinfo=timezone.utc),
            destination_account_id=account.account_id,
        ))
        account.process_transaction(Transaction(
            uuid4(), TransactionType.WITHDRAWAL, Money(Decimal("20"), Currency.EUR),
            datetime(2026, 5, 7, tzinfo=timezone.utc),
            source_account_id=account.account_id,
        ))

        summary, = bank.monthly_summary(2026, 5)
        report = bank.monthly_report(2026, 5)

        self.assertEqual(summary.deposits, Money(Decimal("120"), Currency.EUR))
        self.assertEqual(summary.withdrawals, Money(Decimal("20"), Currency.EUR))
        self.assertEqual(summary.net, Money(Decimal("100"), Currency.EUR))
        self.assertIn("net 100.00", report)
