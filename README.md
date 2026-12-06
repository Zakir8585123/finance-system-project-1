# Banking and Payment System

Python OOP assignment with a domain model, transaction algorithms, a FastAPI web interface, and PostgreSQL persistence.

## Run locally (Windows / PowerShell)

1. Install Python 3.10+ and Docker Desktop.
2. Open this folder in VS Code and create/activate a virtual environment:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

   Calling the virtual environment's Python directly avoids PowerShell's script execution policy blocking `Activate.ps1`.

3. Start PostgreSQL from this project folder:

   ```powershell
   docker compose up -d postgres
   ```

4. Set the local demo database connection and run the app:

   ```powershell
   $env:DATABASE_URL = "postgresql://banking:banking@127.0.0.1:5432/banking"
   .\.venv\Scripts\python.exe main.py
   ```

5. Open <http://127.0.0.1:8000>. FastAPI's interactive API documentation is at <http://127.0.0.1:8000/docs>.
   Stop the app with Ctrl+C. Stop PostgreSQL with `docker compose down`; its data remains in the named Docker volume.

The default server binds to localhost. The demo has no authentication and must not be exposed to a public network. The credentials in `compose.yaml` are for local coursework only.

## Tests

After installing the requirements, run:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The domain, web route, and PostgreSQL adapter unit tests are included. The live PostgreSQL round-trip integration test is skipped unless `TEST_DATABASE_URL` is set. To run it against the local Compose database, use a separate test schema (the test creates and drops its own temporary schema):

```powershell
$env:TEST_DATABASE_URL = "postgresql://banking:banking@127.0.0.1:5432/banking"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The production/demo tables are not touched by that integration test.

## Web routes

- `GET /` — overview and customer/account management
- `POST /customers`, `POST /customers/{id}/update` — create/update customers
- `POST /accounts`, `POST /accounts/{id}/delete` — create/delete accounts
- `POST /transactions` — deposit or withdraw
- `POST /transfers` — same-currency transfer with a ledger leg on both accounts
- `GET /investments`, `POST /investments/calculate` — fixed-rate investment estimate (simulation only)
- `GET /report` — monthly report (`year` and `month` query parameters)
- `GET /analytics` — top accounts and rule-based review alerts
- `GET /api/transactions` — transaction search with date, type, amount, and account filters
- `GET /docs` — generated API documentation

## Persistence and architecture

`banking_system/domain/` contains the OOP model, immutable `Money` and `Transaction` objects, and domain errors. `services/` contains ledger, interest, FX, fraud, analytics, and investment-projection algorithms. `storage/postgres_store.py` stores customers and account metadata as JSONB, while every transaction has its own relational row containing indexed account/date/type/amount/currency fields and its JSONB domain payload. A transfer is one event ID with two account legs. Foreign keys connect accounts to customers and transactions to accounts. Domain `to_dict`/`from_dict` methods handle Decimal, datetime, and UUID conversions. Existing `bank_data.json` records are imported on first startup when the database is empty; the dated FX sample remains a JSON reference dataset.

This persistence adapter rewrites bank rows in a single PostgreSQL transaction after a successful operation. Transaction history is stored separately and rebuilt into the domain model on load. It keeps the assignment's domain model as the source of truth and makes transactions queryable in SQL. The full-snapshot write strategy suits this single-process class demo, not concurrent production banking.

Transfers currently require the two accounts to use the same currency. The investment page is only a projection: for principal `P`, nominal annual rate `r`, and `n` months, it computes `P × (1 + r / 12)^n`, then rounds to cents using `ROUND_HALF_UP`. The assumed rate stays constant, and the simulation does not debit an account or promise an actual return.

```text
banking_system/
  domain/       # Entities, immutable value objects, domain errors
  services/     # Ledger, interest, FX, fraud, analytics algorithms
  storage/      # PostgreSQL adapter, JSON adapter, dated FX data
  web/          # FastAPI routes and shared HTML templates
tests/          # Unit tests
docs/           # UML and algorithm notes
compose.yaml    # Local PostgreSQL service
main.py         # ASGI application startup
```

## Assignment stage summary

- Stage 1: account abstraction, customer and bank entities, immutable money/transaction values.
- Stage 2: deposits/withdrawals, logs, ledger algorithms, filters/reports, and dated FX reference data.
- Stage 3: savings/checking polymorphism, domain exceptions, persistent storage, interest, anomaly review, analytics, tests, and web CRUD.

The persistence implementation now uses PostgreSQL instead of JSON for bank data. JSON remains in use for the optional FX reference data. Explain this implementation choice in the presentation; the domain `to_dict`/`from_dict` conversions remain in place.

## AI Usage Statement

OpenAI Codex (GPT-6) was used in the algorithms, FastAPI web interface, PostgreSQL persistence adapter, and documentation. Prompts included requests to migrate the web layer toPostgreSQL, add an investment projection simulator, and add persistence tests.The output generated has been reviewed and verified by me for technical accuracy, safety, and originality. I bear full responsibility for the work.
