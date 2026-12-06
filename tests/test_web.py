import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from decimal import Decimal
from banking_system.domain.bank import Bank
from banking_system.domain.value_objects import Currency, Money
from banking_system.web.app import BankingRequestHandler

class Stage3Tests(unittest.TestCase):
    def test_web_home_page_renderer_includes_navigation_and_content(self):
        handler = object.__new__(BankingRequestHandler)
        page = handler._page("Demo", "<p>Bank form</p>")

        self.assertIn("Monthly report", page)
        self.assertIn("Analytics", page)
        self.assertIn("<p>Bank form</p>", page)

    def test_web_routes_create_records_and_persist_them(self):
        with TemporaryDirectory() as folder:
            handler = object.__new__(BankingRequestHandler)
            handler.bank = Bank("Web Test Bank")
            customer = handler._new_customer({"name": ["Web Customer"], "email": ["web@example.com"]})
            handler.bank.register_customer(customer)
            account = handler._new_account({
                "owner_id": [str(customer.customer_id)],
                "currency": ["USD"],
                "account_type": ["checking"],
                "withdrawal_limit": ["100"],
            })
            handler.bank.register_account(account)
            handler._add_transaction({
                "account_id": [str(account.account_id)],
                "operation": ["deposit"],
                "amount": ["40"],
                "description": ["web test"],
            })
            path = Path(folder) / "bank.json"
            handler.bank.save(path)

            restored = Bank.load(path)
            self.assertEqual(restored.accounts[0].balance, Money(Decimal("40"), Currency.USD))
            self.assertEqual(restored.customers[0].name, "Web Customer")
