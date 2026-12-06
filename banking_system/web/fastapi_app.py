"""FastAPI routes reusing the existing domain model and HTML templates."""

from __future__ import annotations

import os
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from html import escape
from pathlib import Path
from time import perf_counter
from urllib.parse import parse_qs
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from ..domain.bank import Bank
from ..domain.exceptions import InsufficientFundsError, LimitExceededError, PersistenceError
from ..domain.transaction import TransactionType
from ..domain.value_objects import Currency, Money
from ..storage.json_store import JSONStore
from ..services.fraud import FraudRuleConfig, detect_suspicious_activity
from ..services.investment import project_investment
from ..storage.postgres_store import PostgresBankStore
from .app import TEMPLATE_DIR, BankingRequestHandler, render_template


FRAUD_RULES = FraudRuleConfig({
    Currency.USD: Decimal("10000"), Currency.EUR: Decimal("9000"),
    Currency.GBP: Decimal("8000"), Currency.TRY: Decimal("300000"),
}, max_withdrawals_in_window=3)
logger = logging.getLogger(__name__)


def create_app(store: PostgresBankStore | None = None) -> FastAPI:
    database = store or PostgresBankStore(os.environ.get(
        "DATABASE_URL", "postgresql://banking:banking@127.0.0.1:5432/banking"
    ))
    # FastAPI's built-in OpenTelemetry logger currently calls the OpenTelemetry
    # API with an incompatible positional signature in the pinned release.
    # The app uses Uvicorn's normal logs, so optional telemetry logs are off.
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        logger.info("Initializing PostgreSQL schema")
        database.initialize()
        logger.info("Checking PostgreSQL bank data")
        if not database.is_initialized():
            bank = Bank("Assignment Demo Bank")
            # One-time import preserves the user's existing JSON demo records.
            legacy_path = Path(__file__).parents[1] / "storage" / "data" / "bank_data.json"
            try:
                legacy = JSONStore().read(legacy_path)
                if legacy:
                    bank = Bank.from_dict(legacy)
            except PersistenceError as exc:
                logger.warning("Could not import legacy JSON data: %s", exc)
            logger.info("Saving initial bank data to PostgreSQL")
            database.save(bank)
        logger.info("Database startup complete; accepting requests")
        yield

    application = FastAPI(
        title="Banking and Payment System", version="1.0.0",
        telemetry={"logs": False},
        lifespan=lifespan,
    )

    @application.middleware("http")
    async def log_request_duration(request: Request, call_next):
        started = perf_counter()
        try:
            return await call_next(request)
        finally:
            logger.info("%s %s completed in %.3fs", request.method, request.url.path,
                        perf_counter() - started)

    def handler_for(bank: Bank):
        handler = object.__new__(BankingRequestHandler)
        handler.bank = bank
        return handler

    def page(handler, title: str, content: str) -> HTMLResponse:
        return HTMLResponse(handler._page(title, content))

    def error_page(message: str, status: int = 400) -> HTMLResponse:
        handler = handler_for(Bank("Assignment Demo Bank"))
        content = (
            "<section class='panel error-page'><div class='panel-body padded'>"
            "<span class='badge amber'>Request not completed</span>"
            "<h2 class='panel-title error-heading'>Please review this request</h2>"
            "<p class='error-message'>" + escape(message) + "</p>"
            "<button class='btn btn-secondary' type='button' "
            "onclick=\"if(history.length > 1) history.back(); else window.location.href='/'\">"
            "← Go back</button></div></section>"
        )
        return HTMLResponse(handler._page("Please review", content), status_code=status)

    def friendly_domain_message(exc: Exception) -> str:
        if isinstance(exc, LimitExceededError):
            return "This withdrawal is above the account’s per-transaction limit. Try a smaller amount or choose another account."
        if isinstance(exc, InsufficientFundsError):
            return "There isn’t enough money in this account for that withdrawal. Check the balance and try a smaller amount."
        return str(exc)

    def form_data(raw: bytes) -> dict[str, list[str]]:
        if len(raw) > 100_000:
            raise ValueError("request body is too large")
        return parse_qs(raw.decode("utf-8"))

    @application.get("/", response_class=HTMLResponse)
    def home():
        bank = database.load()
        return page(handler_for(bank), "Banking System", handler_for(bank)._home())

    @application.get("/report", response_class=HTMLResponse)
    def report(year: int | None = None, month: int | None = None):
        bank = database.load()
        now = datetime.now(timezone.utc)
        year, month = year or now.year, month or now.month
        try:
            summaries = bank.monthly_summary(year, month)
            rows = "".join(
                "<tr><td><span class='badge blue'>" + item.currency.value + "</span></td><td>"
                + f"{item.deposits.amount:,.2f}</td><td>{item.withdrawals.amount:,.2f}</td><td class='primary-cell'>"
                + f"{item.net.amount:,.2f}</td><td>{item.transaction_count}</td></tr>"
                for item in summaries
            ) or "<tr><td class='empty-state' colspan='5'>No transactions recorded for this month.</td></tr>"
            content = render_template(
                "report.html", year=str(year), month=str(month),
                period=escape(datetime(year, month, 1).strftime("%B %Y")),
                transaction_count=str(sum(row.transaction_count for row in summaries)),
                currency_count=str(len(summaries)), report_rows=rows,
            )
            return page(handler_for(bank), "Monthly Report", content)
        except (ValueError, TypeError) as exc:
            return error_page(str(exc))

    @application.get("/analytics", response_class=HTMLResponse)
    def analytics():
        bank = database.load()
        helper = handler_for(bank)
        return page(helper, "Analytics", helper._analytics())

    @application.get("/investments", response_class=HTMLResponse)
    def investments():
        helper = handler_for(database.load())
        currency_options = "".join(
            "<option value='" + item.value + "'>" + item.value + "</option>"
            for item in Currency
        )
        content = render_template(
            "investment.html", calculation="", currency_options=currency_options,
        )
        return page(helper, "Investment Simulator", content)

    @application.post("/customers")
    async def add_customer(request: Request):
        return await mutate(request, lambda bank, helper, data: bank.register_customer(helper._new_customer(data)))

    @application.post("/accounts")
    async def add_account(request: Request):
        return await mutate(request, lambda bank, helper, data: bank.register_account(helper._new_account(data)))

    @application.post("/transactions")
    async def add_transaction(request: Request):
        return await mutate(request, lambda bank, helper, data: helper._add_transaction(data))

    @application.post("/transfers")
    async def transfer(request: Request):
        def perform(bank, helper, data):
            source_id = UUID(helper._field(data, "source_account_id"))
            source = next((item for item in bank.accounts if item.account_id == source_id), None)
            if source is None:
                raise ValueError("Choose an existing source account.")
            amount = Money(Decimal(helper._field(data, "amount")), source.currency)
            bank.transfer(
                source_id, UUID(helper._field(data, "destination_account_id")), amount,
                data.get("description", [""])[0].strip(),
            )
        return await mutate(request, perform)

    @application.post("/investments/calculate", response_class=HTMLResponse)
    async def calculate_investment(request: Request):
        try:
            data = form_data(await request.body())
            currency = Currency[BankingRequestHandler._field(data, "currency").upper()]
            principal = Money(Decimal(BankingRequestHandler._field(data, "principal")), currency)
            annual_rate = Decimal(BankingRequestHandler._field(data, "annual_rate_percent")) / Decimal("100")
            months = int(BankingRequestHandler._field(data, "months"))
            projection = project_investment(principal, annual_rate, months)
            calculation = render_template(
                "investment_result.html",
                currency=currency.value,
                principal=f"{projection.principal.amount:,.2f}",
                annual_rate=f"{projection.annual_rate * 100:.2f}",
                months=str(projection.months),
                projected_value=f"{projection.projected_value.amount:,.2f}",
                estimated_interest=f"{projection.estimated_interest.amount:,.2f}",
            )
            helper = handler_for(database.load())
            currency_options = "".join(
                "<option value='" + item.value + "'>" + item.value + "</option>"
                for item in Currency
            )
            content = render_template(
                "investment.html", calculation=calculation, currency_options=currency_options,
            )
            return page(helper, "Investment Simulator", content)
        except (ValueError, TypeError, KeyError, InvalidOperation) as exc:
            return error_page(str(exc), 400)

    @application.post("/customers/{customer_id}/update")
    async def update_customer(customer_id: UUID, request: Request):
        def update(bank, helper, data):
            bank.update_customer(customer_id, name=helper._field(data, "name"), email=helper._field(data, "email"))
        return await mutate(request, update)

    @application.post("/accounts/{account_id}/delete")
    async def delete_account(account_id: UUID, request: Request):
        return await mutate(request, lambda bank, helper, data: bank.remove_account(account_id))

    async def mutate(request: Request, operation):
        try:
            bank = database.load()
            helper = handler_for(bank)
            operation(bank, helper, form_data(await request.body()))
            database.save(bank)
            return RedirectResponse("/", status_code=303)
        except (InsufficientFundsError, LimitExceededError) as exc:
            return error_page(friendly_domain_message(exc), 400)
        except (ValueError, TypeError, KeyError, InvalidOperation) as exc:
            return error_page(str(exc), 400)
        except PersistenceError as exc:
            return error_page(str(exc), 500)

    @application.get("/api/transactions")
    def search_transactions(
        start: datetime | None = None, end: datetime | None = None,
        kind: TransactionType | None = None, min_amount: Decimal | None = None,
        max_amount: Decimal | None = None, account_id: UUID | None = None,
    ):
        bank = database.load()
        currency = None
        if min_amount is not None or max_amount is not None:
            if account_id is None:
                return JSONResponse({"error": "account_id is required for amount filtering"}, status_code=400)
            account = next((item for item in bank.accounts if item.account_id == account_id), None)
            if account is None:
                return JSONResponse({"error": "account was not found"}, status_code=404)
            currency = account.currency
        try:
            results = bank.search_transactions(
                start_date=start, end_date=end, transaction_type=kind,
                min_amount=Money(min_amount, currency) if min_amount is not None else None,
                max_amount=Money(max_amount, currency) if max_amount is not None else None,
                account_id=account_id,
            )
        except (TypeError, ValueError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        return [transaction.to_dict() for transaction in results]

    return application


app = create_app()
