"""Optional PostgreSQL integration test using a temporary isolated schema."""

import os
import unittest
from decimal import Decimal
from uuid import uuid4

from banking_system.domain.account import Account, SavingsAccount
from banking_system.domain.bank import Bank
from banking_system.domain.customer import Customer
from banking_system.domain.value_objects import Currency, Money
from banking_system.storage.postgres_store import PostgresBankStore


TEST_DSN = os.environ.get("TEST_DATABASE_URL")


@unittest.skipUnless(TEST_DSN, "set TEST_DATABASE_URL to run the PostgreSQL integration test")
class PostgresStoreIntegrationTests(unittest.TestCase):
    def setUp(self):
        import psycopg

        self.schema = "test_bank_" + uuid4().hex
        with psycopg.connect(TEST_DSN, autocommit=True) as connection:
            connection.execute(f'CREATE SCHEMA "{self.schema}"')
        self.store = PostgresBankStore(TEST_DSN, schema=self.schema)
        self.store.initialize()

    def tearDown(self):
        import psycopg

        with psycopg.connect(TEST_DSN, autocommit=True) as connection:
            connection.execute(f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE')

    def test_save_load_round_trip_keeps_subclass_and_normalized_transactions(self):
        bank = Bank("Postgres Test Bank")
        customer = Customer("DB Customer", "db@example.com")
        bank.register_customer(customer)
        account = SavingsAccount(
            customer.customer_id, Currency.EUR,
            initial_balance=Money(Decimal("100"), Currency.EUR),
        )
        bank.register_account(account)
        destination = Account(customer.customer_id, Currency.EUR)
        bank.register_account(destination)
        account.deposit(Money(Decimal("12.34"), Currency.EUR), "integration deposit")
        bank.transfer(account.account_id, destination.account_id,
                      Money(Decimal("10"), Currency.EUR), "integration transfer")

        self.store.save(bank)
        restored = self.store.load()

        self.assertEqual(restored.name, "Postgres Test Bank")
        restored_source = next(item for item in restored.accounts if item.account_id == account.account_id)
        restored_destination = next(item for item in restored.accounts if item.account_id == destination.account_id)
        self.assertIsInstance(restored_source, SavingsAccount)
        self.assertEqual(restored_source.balance, Money(Decimal("102.34"), Currency.EUR))
        self.assertEqual(restored_destination.balance, Money(Decimal("10"), Currency.EUR))
        self.assertEqual(len(restored.transaction_history()), 2)
        with self.store._connect() as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM transactions").fetchone()[0], 3)

    def test_initialize_upgrades_legacy_transaction_primary_key(self):
        with self.store._connect() as connection:
            connection.execute("DROP TABLE transactions")
            connection.execute("""
                CREATE TABLE transactions (
                    transaction_id UUID PRIMARY KEY,
                    account_id UUID NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
                    occurred_at TIMESTAMPTZ NOT NULL,
                    transaction_type TEXT NOT NULL,
                    amount NUMERIC NOT NULL,
                    currency TEXT NOT NULL,
                    payload JSONB NOT NULL
                )
            """)

        self.store.initialize()

        with self.store._connect() as connection:
            primary_columns = connection.execute("""
                SELECT array_agg(attribute.attname::text ORDER BY key_column.ordinality)
                FROM pg_constraint AS constraint_row
                CROSS JOIN LATERAL unnest(constraint_row.conkey)
                    WITH ORDINALITY AS key_column(attribute_number, ordinality)
                JOIN pg_attribute AS attribute
                    ON attribute.attrelid = constraint_row.conrelid
                    AND attribute.attnum = key_column.attribute_number
                WHERE constraint_row.conrelid = 'transactions'::regclass
                    AND constraint_row.contype = 'p'
            """).fetchone()[0]
        self.assertEqual(primary_columns, ["transaction_id", "account_id"])


if __name__ == "__main__":
    unittest.main()
