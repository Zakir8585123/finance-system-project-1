# UML and Stage 1 deviations

```mermaid
classDiagram
    class AbstractAccount {
      <<abstract>>
      +balance Money
      +deposit(amount) Transaction
      +withdraw(amount) Transaction
      +process_transaction(transaction) Transaction
    }
    AbstractAccount <|-- Account
    Account <|-- SavingsAccount
    Account <|-- CheckingAccount
    class SavingsAccount {
      +monthly_interest_rate Decimal
      +monthly_update(as_of) Transaction
    }
    class CheckingAccount {
      +withdrawal_limit Money
    }
    class TransactionRow {
      +transaction_id UUID
      +account_id UUID
      +occurred_at datetime
      +transaction_type string
      +amount Decimal
      +currency string
    }
    class InvestmentProjectionService {
      +project_investment(principal, annual_rate, months)
    }
    class FastAPIWebApp
    Bank "1" o-- "*" Customer
    Customer "1" o-- "*" AbstractAccount
    AbstractAccount "1" o-- "*" Transaction
    Transaction --> Money
    Bank --> LedgerService
    Bank --> PostgresBankStore
    PostgresBankStore --> PostgreSQL
    PostgreSQL --> TransactionRow
    Bank --> AnalyticsService
    FastAPIWebApp --> InvestmentProjectionService
    Bank --> FraudService
    ExchangeRateClient --> ExchangeRateTable
```

## Changes from the Stage 1 sketch

- `Account` is a concrete basic account under `AbstractAccount`; Stage 3 added `SavingsAccount` and `CheckingAccount` as policy subclasses.
- `TransactionType`, `Money`, and transaction serialization live in their own domain modules.
- Ledger calculations, exchange-rate access, interest, fraud detection, analytics, and JSON persistence are separate services/adapters rather than methods containing their algorithms inside `Bank`.
- `Bank` remains the coordinator and offers compatibility-facing methods that delegate to those services.
- FastAPI serves the existing HTML templates and exposes a transaction search endpoint. Routes coordinate requests; domain operations remain on `Bank`, `Account`, and their services.
- `PostgresBankStore` stores customer and account payloads as JSONB and ledger events in a dedicated PostgreSQL transaction table. Foreign keys connect transaction and account rows to their owners. Domain serialization remains responsible for UUID, Decimal, and datetime conversion.
- Transfers are represented by the same event ID in the source and destination account ledgers; the database uses a composite transaction/account key to persist both legs.
- The web layer includes a fixed-rate investment projection simulator. It calculates an estimate only and does not alter account balances.
- `JSONStore` remains for the documented one-time legacy import and FX reference data; PostgreSQL is the current bank-data store.
