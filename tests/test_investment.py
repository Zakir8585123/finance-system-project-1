import unittest
from decimal import Decimal

from banking_system.domain.value_objects import Currency, Money
from banking_system.services.investment import project_investment


class InvestmentProjectionTests(unittest.TestCase):
    def test_compounds_annual_nominal_rate_monthly_and_rounds_to_cents(self):
        projection = project_investment(
            Money(Decimal("1000"), Currency.USD), Decimal("0.12"), 12,
        )

        self.assertEqual(projection.projected_value, Money(Decimal("1126.83"), Currency.USD))
        self.assertEqual(projection.estimated_interest, Money(Decimal("126.83"), Currency.USD))

    def test_zero_rate_keeps_principal_unchanged(self):
        projection = project_investment(
            Money(Decimal("250"), Currency.EUR), Decimal("0"), 36,
        )
        self.assertEqual(projection.projected_value, projection.principal)
        self.assertEqual(projection.estimated_interest.amount, Decimal("0.00"))

    def test_rejects_invalid_amount_rate_and_period(self):
        with self.assertRaises(ValueError):
            project_investment(Money(Decimal("0"), Currency.USD), Decimal("0.05"), 12)
        with self.assertRaises(ValueError):
            project_investment(Money(Decimal("100"), Currency.USD), Decimal("1.1"), 12)
        with self.assertRaises(ValueError):
            project_investment(Money(Decimal("100"), Currency.USD), Decimal("0.05"), 0)
