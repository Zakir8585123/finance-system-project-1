# Banking and Payment System — Design

## 1. Purpose

This project models a small bank for an object-based programming assignment. It supports customers and accounts, deposits, withdrawals, same-currency transfers, transaction history, monthly reports, rule-based review alerts, and a fixed-rate investment projection. The FastAPI application provides a simple web interface; PostgreSQL stores the bank data between runs.

The application is a coursework simulation. It does not connect to payment networks, offer investment products, or provide real financial advice.

## 2. Architecture

The code is split into four responsibilities:

| Area | Location | Responsibility |
| --- | --- | --- |
| Domain | `banking_system/domain/` | Banking entities, immutable values, validation, and domain errors |
| Services | `banking_system/services/` | Ledger calculations, reports, FX reference data, interest, fraud review, analytics, and investment estimates |
| Storage | `banking_system/storage/` | PostgreSQL persistence and JSON support for reference/legacy data |
| Web | `banking_system/web/` | FastAPI routes and HTML rendering |

`main.py` starts Uvicorn and imports the configured FastAPI application. It contains no banking rules. The web layer converts HTTP form data into domain calls. The domain validates and applies operations; the storage adapter persists the resulting bank state.

```mermaid
flowchart TD
    User[Browser / API client] --> Web[FastAPI web layer]
    Web --> Bank[Bank coordinator]
    Bank --> Customer[Customer]
    Bank --> Account[AbstractAccount / Account policies]
    Account --> Transaction[Immutable Transaction]
    Account --> Money[Immutable Money and Currency]
    Bank --> Services[Ledger, interest, fraud, analytics, FX]
    Web --> Investment[Investment projection service]
    Web --> Store[PostgresBankStore]
    Store --> DB[(PostgreSQL)]
    FX[FX JSON sample] --> FXService[ExchangeRateClient]
```

## 3. Domain model

- **`Bank`** owns the registered customers and accounts. It coordinates transfers and delegates transaction search, monthly summaries, and analytics to service functions.
- **`Customer`** stores identity, subscription/plan fields, and the IDs of their accounts.
- **`AbstractAccount`** defines the account operation contract. **`Account`** implements the base behavior. **`SavingsAccount`** adds monthly interest updates; **`CheckingAccount`** enforces a per-transaction withdrawal limit.
- **`Transaction`** is a frozen record containing an ID, type, positive `Money` amount, timezone-aware timestamp, description, account endpoints, and the resulting balance where applicable.
- **`Money`** is an immutable value containing a `Decimal` amount and a `Currency`. Addition and subtraction require matching currencies and return new values.
- **Domain exceptions** in `exceptions.py` communicate invalid amounts, insufficient funds, limits, and persistence errors to the layer that handles the request.

Account transaction lists are exposed as tuple snapshots. Current balance is calculated by iterating from the opening balance over the account’s transaction history. The stored resulting balance is useful as an audit value, but the history is the source used to recalculate the balance.

## 4. Main operation flows

### Deposit or withdrawal

1. The web route reads and parses the submitted account, amount, currency, and description.
2. `Money` and account validation reject incompatible currencies, non-positive amounts, and invalid inputs.
3. The account processes a transaction. A withdrawal also checks available funds and any checking-account limit.
4. The transaction is appended to the account ledger with its resulting balance.
5. The bank snapshot is saved through `PostgresBankStore`.

### Transfer

The bank requires two different registered accounts using the same currency. It validates the amount and source account’s balance and limit, then creates one transfer event with a debit ledger leg for the source and a credit leg for the destination. The event ID is shared by both legs so they can be recognized as one bank event.

### Search and monthly report

The ledger service iterates transaction history and can filter by date interval, transaction type, amount range, and account. Monthly summaries group by currency so values with different units are never added together. Empty searches/reports produce empty results rather than fabricated totals.

## 5. Service algorithms

- **Interest:** `SavingsAccount.monthly_update` applies a configured monthly rate to the current balance. The interest service rounds to cents using `ROUND_HALF_UP`; the resulting credit is recorded as a transaction and cannot be applied twice in one calendar month.
- **Fraud review:** configurable per-currency withdrawal thresholds flag large withdrawals; a sliding time window flags accounts exceeding the configured withdrawal count. Alerts indicate activity for review, not proof of fraud.
- **Analytics:** top account volume is based on transaction count, avoiding invalid comparisons between currencies.
- **FX data:** `ExchangeRateClient` uses the remote provider when available, then falls back to the dated JSON sample and an embedded illustrative sample if needed. Sample values are not presented as guaranteed live rates.
- **Investment projection:** for principal `P`, annual nominal rate `r`, and `n` months, the simulator estimates `P × (1 + r / 12)^n`, then rounds to cents. It assumes a constant rate and does not modify any account.

Detailed formulas, thresholds, and false-positive considerations are in [`algorithm_notes.md`](algorithm_notes.md).

## 6. Persistence design

`PostgresBankStore` stores bank metadata, customer payloads, and account payloads in PostgreSQL. Transaction events have typed columns for account, timestamp, kind, amount, and currency plus a JSONB domain payload. Account/customer relationships and transaction/account relationships are represented with database foreign keys. A transfer is represented by two account rows sharing its event ID.

Domain `to_dict`/`from_dict` methods serialize UUIDs, `Decimal` values, and datetimes into JSON-friendly forms and reconstruct them when loading. On first startup, the app can import an existing local JSON bank file into an empty PostgreSQL store. The FX sample remains a separate JSON reference file.

The store saves a bank snapshot in a database transaction after an operation. This is a simple single-process coursework approach; concurrent production banking would require stronger transaction and conflict handling.

## 7. Web interface and error handling

The FastAPI app provides pages and form/API routes for customer and account management, deposits/withdrawals, transfers, monthly reports, analytics, and investment estimates. The HTML templates share a common base. Domain errors are translated into understandable request messages; database failures are logged and surfaced as persistence errors rather than silently ignored.

The local demo has no authentication. It is intended to run on localhost for coursework demonstration.

## 8. Tests

The `tests/` directory covers value-object behavior and immutability, account and bank operations, limits and interest, filters and reports, FX fallbacks, fraud and analytics rules, JSON/PostgreSQL persistence, and web routes. PostgreSQL integration tests require `TEST_DATABASE_URL`; the regular suite can run without a live database.

Run the suite from the project root with:

```powershell
python -m unittest discover -s tests -v
```

## 9. Stage 1 design changes

The original design focused on the core entities and account abstraction. The implementation keeps those entities and adds separate services and adapters as later requirements were introduced. Bank data persistence uses PostgreSQL, with JSON retained for the dated FX reference data and optional legacy import. The web layer uses FastAPI, and the investment feature is an estimate-only calculation. These are implementation extensions; the core domain remains independent of HTTP request handling.
