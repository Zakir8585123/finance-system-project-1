"""PostgreSQL persistence adapter for the Bank aggregate.

Customers, accounts, and transaction events are stored in separate PostgreSQL
tables. Domain serialization stays in ``to_dict``/``from_dict``; transaction
rows are independently queryable and retain owner/account referential integrity.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import re
from typing import Any
from uuid import UUID

from ..domain.bank import Bank
from ..domain.exceptions import PersistenceError


class PostgresBankStore:
    def __init__(self, dsn: str, *, schema: str | None = None) -> None:
        if not isinstance(dsn, str) or not dsn.strip():
            raise ValueError("DATABASE_URL must be a non-empty PostgreSQL connection string")
        if schema is not None and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema):
            raise ValueError("schema must be a simple PostgreSQL identifier")
        self._dsn = dsn
        self._schema = schema

    def _connect(self):
        try:
            import psycopg
        except ImportError as exc:
            raise PersistenceError("PostgreSQL support is missing; install requirements.txt") from exc
        # Do not let a missing/unreachable local server leave Uvicorn stuck at
        # "Waiting for application startup" indefinitely.
        connection = psycopg.connect(self._dsn, connect_timeout=5)
        if self._schema is not None:
            from psycopg import sql

            connection.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(self._schema)))
        return connection

    def initialize(self) -> None:
        try:
            with self._connect() as connection:
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS bank_metadata (
                        singleton_id SMALLINT PRIMARY KEY CHECK (singleton_id = 1),
                        name TEXT NOT NULL
                    )
                """)
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS customers (
                        customer_id UUID PRIMARY KEY,
                        payload JSONB NOT NULL
                    )
                """)
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS accounts (
                        account_id UUID PRIMARY KEY,
                        owner_id UUID NOT NULL REFERENCES customers(customer_id) ON DELETE CASCADE,
                        payload JSONB NOT NULL
                    )
                """)
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS transactions (
                        transaction_id UUID NOT NULL,
                        account_id UUID NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
                        occurred_at TIMESTAMPTZ NOT NULL,
                        transaction_type TEXT NOT NULL,
                        amount NUMERIC NOT NULL,
                        currency TEXT NOT NULL,
                        payload JSONB NOT NULL,
                        PRIMARY KEY (transaction_id, account_id)
                    )
                """)
                # Upgrade databases created before transfers used a shared event
                # ID in the two account ledgers.
                connection.execute("""
                    DO $$
                    DECLARE primary_columns text[];
                    BEGIN
                        SELECT array_agg(attribute.attname::text ORDER BY key_column.ordinality)
                        INTO primary_columns
                        FROM pg_constraint AS constraint_row
                        CROSS JOIN LATERAL unnest(constraint_row.conkey)
                            WITH ORDINALITY AS key_column(attribute_number, ordinality)
                        JOIN pg_attribute AS attribute
                            ON attribute.attrelid = constraint_row.conrelid
                            AND attribute.attnum = key_column.attribute_number
                        WHERE constraint_row.conrelid = 'transactions'::regclass
                            AND constraint_row.contype = 'p';
                        IF primary_columns IS DISTINCT FROM ARRAY['transaction_id', 'account_id']::text[] THEN
                            ALTER TABLE transactions DROP CONSTRAINT IF EXISTS transactions_pkey;
                            ALTER TABLE transactions ADD CONSTRAINT transactions_pkey
                                PRIMARY KEY (transaction_id, account_id);
                        END IF;
                    END $$;
                """)
                connection.execute("CREATE INDEX IF NOT EXISTS accounts_owner_idx ON accounts(owner_id)")
                connection.execute(
                    "CREATE INDEX IF NOT EXISTS transactions_account_time_idx ON transactions(account_id, occurred_at)"
                )
        except Exception as exc:
            raise PersistenceError(f"could not initialize PostgreSQL storage: {exc}") from exc

    def load(self, default_name: str = "Assignment Demo Bank") -> Bank:
        try:
            with self._connect() as connection:
                metadata = connection.execute(
                    "SELECT name FROM bank_metadata WHERE singleton_id = 1"
                ).fetchone()
                if metadata is None:
                    return Bank(default_name)
                customers = [row[0] for row in connection.execute(
                    "SELECT payload FROM customers ORDER BY customer_id"
                ).fetchall()]
                accounts = [row[0] for row in connection.execute(
                    "SELECT payload FROM accounts ORDER BY account_id"
                ).fetchall()]
                transaction_rows = connection.execute(
                    "SELECT account_id, payload FROM transactions ORDER BY occurred_at, transaction_id"
                ).fetchall()
            transactions_by_account: dict[UUID, list[dict[str, Any]]] = {}
            for account_id, payload in transaction_rows:
                transactions_by_account.setdefault(account_id, []).append(payload)
            for account in accounts:
                saved_events = transactions_by_account.get(UUID(account["account_id"]))
                # Backward compatibility: previous app versions kept events nested
                # inside the account payload until its first save after migration.
                if saved_events is not None:
                    account["transactions"] = saved_events
            return Bank.from_dict({
                "schema_version": 1, "name": metadata[0],
                "customers": customers, "accounts": accounts,
            })
        except PersistenceError:
            raise
        except Exception as exc:
            raise PersistenceError(f"could not load PostgreSQL data: {exc}") from exc

    def is_initialized(self) -> bool:
        """Return whether a bank record exists, including an intentionally empty bank."""
        try:
            with self._connect() as connection:
                row = connection.execute(
                    "SELECT 1 FROM bank_metadata WHERE singleton_id = 1"
                ).fetchone()
            return row is not None
        except Exception as exc:
            raise PersistenceError(f"could not inspect PostgreSQL data: {exc}") from exc

    def save(self, bank: Bank) -> None:
        try:
            from psycopg.types.json import Jsonb

            data: dict[str, Any] = bank.to_dict()
            with self._connect() as connection:
                connection.execute("""
                    INSERT INTO bank_metadata(singleton_id, name) VALUES (1, %s)
                    ON CONFLICT(singleton_id) DO UPDATE SET name = EXCLUDED.name
                """, (data["name"],))
                connection.execute("DELETE FROM transactions")
                connection.execute("DELETE FROM accounts")
                connection.execute("DELETE FROM customers")
                cursor = connection.cursor()
                customer_rows = [
                    (UUID(customer["customer_id"]), Jsonb(customer))
                    for customer in data["customers"]
                ]
                if customer_rows:
                    cursor.executemany(
                        "INSERT INTO customers(customer_id, payload) VALUES (%s, %s)",
                        customer_rows,
                    )
                account_rows = []
                transaction_rows = []
                for account in data["accounts"]:
                    events = account.get("transactions", [])
                    account_payload = {**account, "transactions": []}
                    account_id = UUID(account["account_id"])
                    account_rows.append((account_id, UUID(account["owner_id"]), Jsonb(account_payload)))
                    for event in events:
                        amount = event["amount"]
                        transaction_rows.append((
                            UUID(event["transaction_id"]), account_id,
                            datetime.fromisoformat(event["occurred_at"]), event["transaction_type"],
                            Decimal(amount["amount"]), amount["currency"], Jsonb(event),
                        ))
                if account_rows:
                    cursor.executemany(
                        "INSERT INTO accounts(account_id, owner_id, payload) VALUES (%s, %s, %s)",
                        account_rows,
                    )
                if transaction_rows:
                    cursor.executemany("""
                        INSERT INTO transactions(
                            transaction_id, account_id, occurred_at, transaction_type,
                            amount, currency, payload
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """, transaction_rows)
        except Exception as exc:
            raise PersistenceError(f"could not save PostgreSQL data: {exc}") from exc
