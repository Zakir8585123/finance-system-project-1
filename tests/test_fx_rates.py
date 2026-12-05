import unittest
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from banking_system.domain.value_objects import Currency, Money
from banking_system.services.fx_rates import ExchangeRateClient, ExchangeRateTable

class ExchangeRateTests(unittest.TestCase):
    def test_conversion_uses_dated_reference_rate(self):
        table = ExchangeRateTable(
            base=Currency.USD,
            rates={Currency.EUR: Decimal("0.90")},
            as_of=date(2026, 6, 1),
            source="test provider",
        )

        self.assertEqual(
            table.convert(Money(Decimal("10"), Currency.USD), Currency.EUR),
            Money(Decimal("9.00"), Currency.EUR),
        )
        with self.assertRaises(TypeError):
            table.rates[Currency.EUR] = Decimal("1")

    @patch("banking_system.services.fx_rates.urlopen")
    def test_client_fetches_and_parses_provider_rates(self, mock_urlopen):
        mock_urlopen.return_value = BytesIO(
            b'[{"date":"2026-06-01","base":"USD","quote":"EUR","rate":0.9}]'
        )

        table = ExchangeRateClient().fetch_latest(Currency.USD, [Currency.EUR])

        self.assertEqual(table.as_of, date(2026, 6, 1))
        self.assertEqual(table.rates[Currency.EUR], Decimal("0.9"))
        self.assertEqual(table.source, "Frankfurter (frankfurter.dev)")

    @patch("banking_system.services.fx_rates.urlopen", side_effect=OSError("offline"))
    def test_client_falls_back_to_dated_sample_when_api_is_unavailable(self, _mock_urlopen):
        table = ExchangeRateClient().fetch_latest(Currency.USD, [Currency.EUR])

        self.assertEqual(table.as_of, date(2026, 1, 1))
        self.assertEqual(table.rates[Currency.EUR], Decimal("0.92"))
        self.assertIn("fallback", table.source)

    @patch("banking_system.services.fx_rates.urlopen", side_effect=OSError("offline"))
    def test_client_uses_embedded_sample_when_json_file_is_corrupt(self, _mock_urlopen):
        with TemporaryDirectory() as folder:
            sample = Path(folder) / "fx.json"
            sample.write_text("not json", encoding="utf-8")
            table = ExchangeRateClient(sample).fetch_latest(Currency.USD, [Currency.GBP])

        self.assertEqual(table.as_of, date(2026, 1, 1))
        self.assertEqual(table.rates[Currency.GBP], Decimal("0.78"))
        self.assertIn("Embedded illustrative sample", table.source)
