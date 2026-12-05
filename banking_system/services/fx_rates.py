"""Dated FX reference data from JSON or an optional public API."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from json import JSONDecodeError, loads
from pathlib import Path
from types import MappingProxyType
from typing import Iterable, Mapping
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from ..domain.value_objects import Currency, Money


@dataclass(frozen=True, slots=True)
class ExchangeRateTable:
    """Rates mean one base unit equals ``rate`` quote units."""

    base: Currency
    rates: Mapping[Currency, Decimal]
    as_of: date
    source: str

    def __post_init__(self) -> None:
        cleaned: dict[Currency, Decimal] = {}
        for currency, rate in self.rates.items():
            if not isinstance(currency, Currency):
                raise TypeError("rate keys must be Currency values")
            try:
                value = rate if isinstance(rate, Decimal) else Decimal(str(rate))
            except (InvalidOperation, TypeError, ValueError) as exc:
                raise ValueError("rates must be positive finite decimals") from exc
            if not value.is_finite() or value <= 0:
                raise ValueError("rates must be positive finite decimals")
            cleaned[currency] = value
        cleaned[self.base] = Decimal("1")
        object.__setattr__(self, "rates", MappingProxyType(cleaned))

    def convert(self, money: Money, target: Currency) -> Money:
        if money.currency is not self.base:
            raise ValueError(f"table base is {self.base.value}, not {money.currency.value}")
        if target not in self.rates:
            raise ValueError(f"no rate available for {target.value}")
        return Money(money.amount * self.rates[target], target)


class ExchangeRateClient:
    API_URL = "https://api.frankfurter.dev/v2/rates"
    _EMBEDDED_SAMPLE = {"as_of": "2026-01-01", "base": "USD", "rates": {"EUR": "0.92", "GBP": "0.78", "TRY": "34.50"}}

    def __init__(self, sample_path: str | Path | None = None) -> None:
        self.sample_path = Path(sample_path) if sample_path else Path(__file__).parents[1] / "storage" / "data" / "fx_rates.json"

    def fetch_latest(self, base: Currency, quotes: Iterable[Currency] | None = None) -> ExchangeRateTable:
        if not isinstance(base, Currency):
            raise TypeError("base must be a Currency value")
        quote_list = tuple(quotes) if quotes is not None else tuple(Currency)
        if any(not isinstance(currency, Currency) for currency in quote_list):
            raise TypeError("quotes must contain Currency values")
        quote_list = tuple(item for item in dict.fromkeys(quote_list) if item is not base)
        if not quote_list:
            raise ValueError("at least one quote currency different from the base is required")
        try:
            return self._fetch_remote(base, quote_list)
        except (OSError, TimeoutError, ValueError):
            return self._load_fallback(base, quote_list)

    def _fetch_remote(self, base: Currency, quotes: tuple[Currency, ...]) -> ExchangeRateTable:
        params = {"base": base.value.lower(), "quotes": ",".join(item.value.lower() for item in quotes)}
        request = Request(f"{self.API_URL}?{urlencode(params)}", headers={"Accept": "application/json"})
        try:
            with urlopen(request, timeout=10) as response:
                rows = loads(response.read().decode("utf-8"))
        except (OSError, TimeoutError, UnicodeError, JSONDecodeError) as exc:
            raise ValueError("exchange-rate request failed") from exc
        try:
            if not isinstance(rows, list) or not rows:
                raise ValueError("empty or malformed exchange-rate response")
            as_of = date.fromisoformat(rows[0]["date"])
            rates = {Currency[row["quote"].upper()]: Decimal(str(row["rate"])) for row in rows}
        except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
            raise ValueError("exchange-rate response was invalid") from exc
        return ExchangeRateTable(base, rates, as_of, "Frankfurter (frankfurter.dev)")

    def _load_fallback(self, base: Currency, quotes: tuple[Currency, ...]) -> ExchangeRateTable:
        try:
            raw = loads(self.sample_path.read_text(encoding="utf-8"))
            sample_base = Currency[raw["base"]]
            base_rates = {Currency[key]: Decimal(str(value)) for key, value in raw["rates"].items()}
            snapshot = ExchangeRateTable(sample_base, base_rates, date.fromisoformat(raw["as_of"]), raw["source"])
        except (OSError, UnicodeError, JSONDecodeError, KeyError, TypeError, ValueError, InvalidOperation, AttributeError):
            raw = self._EMBEDDED_SAMPLE
            sample_base = Currency[raw["base"]]
            base_rates = {Currency[key]: Decimal(value) for key, value in raw["rates"].items()}
            snapshot = ExchangeRateTable(
                sample_base, base_rates, date.fromisoformat(raw["as_of"]),
                "Embedded illustrative sample (file missing or invalid)",
            )
        units_per_usd = snapshot.rates.get(base)
        if units_per_usd is None:
            return ExchangeRateTable(base, {}, snapshot.as_of, f"{snapshot.source}; no sample for {base.value}")
        converted = {quote: snapshot.rates[quote] / units_per_usd for quote in quotes if quote in snapshot.rates}
        return ExchangeRateTable(base, converted, snapshot.as_of, f"{snapshot.source} (fallback; illustrative, not live)")
