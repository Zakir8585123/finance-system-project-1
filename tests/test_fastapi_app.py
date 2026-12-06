"""Route-level tests using an isolated in-memory Bank store."""

from decimal import Decimal
import unittest

from fastapi.testclient import TestClient

from banking_system.domain.account import Account, CheckingAccount
from banking_system.domain.bank import Bank
from banking_system.domain.customer import Customer
from banking_system.domain.value_objects import Currency, Money
from banking_system.web.fastapi_app import create_app


class MemoryBankStore:
    def __init__(self, bank: Bank | None = None):
        self.bank = bank or Bank("API Test Bank")
        self.save_count = 0

    def initialize(self):
        pass

    def is_initialized(self):
        return True

    def load(self):
        return Bank.from_dict(self.bank.to_dict())

    def save(self, bank):
        self.bank = Bank.from_dict(bank.to_dict())
        self.save_count += 1


class FastAPIRouteTests(unittest.TestCase):
    def setUp(self):
        self.customer = Customer("Test Customer", "test@example.com")
        self.bank = Bank("API Test Bank")
        self.bank.register_customer(self.customer)
        self.account = CheckingAccount(
            self.customer.customer_id, Currency.USD,
            initial_balance=Money(Decimal("500"), Currency.USD),
            withdrawal_limit=Money(Decimal("200"), Currency.USD),
        )
        self.bank.register_account(self.account)
        self.destination = Account(self.customer.customer_id, Currency.USD)
        self.bank.register_account(self.destination)
        self.store = MemoryBankStore(self.bank)
        self.client_context = TestClient(create_app(self.store), follow_redirects=False)
        self.client = self.client_context.__enter__()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)

    def test_home_report_and_analytics_pages_render(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/report?year=2026&month=12").status_code, 200)
        self.assertEqual(self.client.get("/analytics").status_code, 200)

    def test_create_customer_redirects_and_persists(self):
        response = self.client.post("/customers", data={"name": "New User", "email": "new@example.com"})

        self.assertEqual(response.status_code, 303)
        self.assertEqual(self.store.save_count, 1)
        self.assertEqual(self.store.bank.customers[-1].name, "New User")

    def test_transaction_form_persists_then_search_endpoint_filters_it(self):
        response = self.client.post("/transactions", data={
            "account_id": str(self.account.account_id), "operation": "deposit",
            "amount": "25.50", "description": "cash deposit",
        })
        self.assertEqual(response.status_code, 303)

        filtered = self.client.get("/api/transactions", params={
            "kind": "deposit", "min_amount": "20", "max_amount": "30",
            "account_id": str(self.account.account_id),
        })
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual(len(filtered.json()), 1)
        self.assertEqual(filtered.json()[0]["amount"]["amount"], "25.50")

    def test_invalid_transaction_does_not_save_state(self):
        response = self.client.post("/transactions", data={
            "account_id": str(self.account.account_id), "operation": "withdraw",
            "amount": "900", "description": "too much",
        })

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.store.save_count, 0)
        self.assertEqual(self.store.bank.accounts[0].balance.amount, Decimal("500"))

    def test_withdrawal_limit_error_is_friendly_and_has_a_back_button(self):
        response = self.client.post("/transactions", data={
            "account_id": str(self.account.account_id), "operation": "withdraw",
            "amount": "250", "description": "over the account limit",
        })

        self.assertEqual(response.status_code, 400)
        self.assertIn("This withdrawal is above the account’s per-transaction limit", response.text)
        self.assertIn("Go back", response.text)
        self.assertEqual(self.store.save_count, 0)

    def test_search_rejects_inverted_amount_range(self):
        response = self.client.get("/api/transactions", params={
            "min_amount": "80", "max_amount": "10", "account_id": str(self.account.account_id),
        })
        self.assertEqual(response.status_code, 400)

    def test_transfer_form_records_both_account_ledger_legs(self):
        response = self.client.post("/transfers", data={
            "source_account_id": str(self.account.account_id),
            "destination_account_id": str(self.destination.account_id),
            "amount": "50", "description": "test transfer",
        })

        self.assertEqual(response.status_code, 303)
        restored = self.store.bank
        source, destination = restored.accounts
        self.assertEqual(source.balance.amount, Decimal("450"))
        self.assertEqual(destination.balance.amount, Decimal("50"))
        self.assertEqual(source.transactions[0].transaction_id, destination.transactions[0].transaction_id)

    def test_investment_simulator_shows_projection_without_saving(self):
        response = self.client.post("/investments/calculate", data={
            "principal": "1000", "currency": "USD",
            "annual_rate_percent": "12", "months": "12",
        })

        self.assertEqual(response.status_code, 200)
        self.assertIn("1,126.83 USD", response.text)
        self.assertIn("Simulation", response.text)
        self.assertEqual(self.store.save_count, 0)

    def test_investment_simulator_returns_a_clear_client_error_for_bad_amount(self):
        response = self.client.post("/investments/calculate", data={
            "principal": "not-a-number", "currency": "USD",
            "annual_rate_percent": "6", "months": "12",
        })
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
