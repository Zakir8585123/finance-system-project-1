# Algorithm notes

## Running balance and reports

`calculate_running_balance` starts with the account's opening `Money` and visits each transaction in ledger order. Deposits and interest credits are added; withdrawals are subtracted. The resulting balance stored on each transaction is checked when the event is recorded, but is not used as the source of truth for the current balance. Monthly summaries iterate over the bank history and group by currency so amounts in different units are never summed together.

Transaction filtering supports inclusive timezone-aware start/end datetimes, transaction type, minimum/maximum `Money` bounds, and account ID. Currency on an amount bound limits matches to that currency. Inverted dates/ranges are rejected.

## Compound interest

For a savings account, each monthly update computes:

```text
interest = current_balance x monthly_interest_rate
new_balance = current_balance + rounded_interest
```

The configured rate is a monthly rate from 0 through 1. Interest is rounded to cents using `ROUND_HALF_UP`. The resulting interest is a ledger transaction and becomes part of the next month's principal. Only one credit can be applied per calendar month. A zero-rounded credit creates no transaction.

## Fraud review rules

`FraudRuleConfig` accepts per-currency large-withdrawal thresholds, a rolling time window, and a maximum withdrawal count for that window. A single withdrawal greater than its configured threshold triggers `large_withdrawal`. More than the configured number of withdrawals inside the rolling interval triggers `frequent_withdrawals`. The scan sorts events by timestamp and then uses a sliding window.

These are review signals, not findings of fraud. Cash needs, scheduled payments, travel, and shared household activity can trigger false positives. Thresholds should be tuned for the intended demonstration dataset.

## Analytics

Top account volume is ranked by transaction count, avoiding comparisons of currency amounts across accounts. Results are ordered descending by count with account ID as a stable tie-breaker.

## External reference data

`ExchangeRateClient` requests dated reference data from Frankfurter when available. If retrieval or validation fails it reads `storage/data/fx_rates.json`; if that file is unavailable or malformed it uses a dated embedded illustrative sample. Both fallback sources are explicitly marked as sample/mock data, not live financial rates.

## PostgreSQL persistence

`PostgresBankStore` stores customers and account metadata in separate PostgreSQL tables; account rows reference their owner with a foreign key. Ledger events live in a transaction table with typed account, timestamp, kind, amount, and currency columns plus a JSONB domain payload. On load, events are reassembled through the domain `from_dict()` method. Old account JSONB rows that still contain embedded transactions are accepted until the next save. A successful request saves the complete bank snapshot in one database transaction. This deliberately simple snapshot approach suits the low-volume coursework demo; simultaneous writers could overwrite one another, so it is not a production ledger design.

## Account transfers

A transfer requires distinct registered accounts with the same currency. The bank validates the source balance and any checking-account withdrawal limit before writing. It appends the same transfer ID to both ledgers: the source leg reduces its balance and the destination leg increases its balance. Running balance applies the correct leg for each account, while bank-level history and monthly reports count the shared transfer ID once. Currency conversion is intentionally outside this transfer operation.

## Investment projection

The simulator computes `future_value = principal × (1 + annual_rate / 12)^months`, using a fixed nominal annual rate compounded monthly. It rounds the projected value to two decimal places with `ROUND_HALF_UP`; estimated interest is projected value minus the rounded starting principal. It assumes no contributions, fees, tax, rate changes, or market volatility. The calculation is illustrative and does not execute an investment.
