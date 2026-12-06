"""HTTP routes and HTML rendering for the local classroom interface."""

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from html import escape
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from string import Template
from urllib.parse import parse_qs, urlparse
from uuid import UUID

from ..domain.account import Account, CheckingAccount, SavingsAccount
from ..domain.bank import Bank
from ..domain.customer import Customer
from ..domain.exceptions import InsufficientFundsError, LimitExceededError, PersistenceError
from ..domain.value_objects import Currency, Money
from ..services.fraud import FraudRuleConfig, detect_suspicious_activity


TEMPLATE_DIR = Path(__file__).with_name("templates")
FRAUD_RULES = FraudRuleConfig({
    Currency.USD: Decimal("10000"), Currency.EUR: Decimal("9000"),
    Currency.GBP: Decimal("8000"), Currency.TRY: Decimal("300000"),
}, max_withdrawals_in_window=3)


def render_template(name: str, **values: str) -> str:
    source = (TEMPLATE_DIR / name).read_text(encoding="utf-8")
    return Template(source).substitute(**values)


class BankingRequestHandler(BaseHTTPRequestHandler):
    bank: Bank
    data_path: Path

    def _reply(self, body: str, status: int = 200) -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _page(self, title: str, content: str) -> str:
        return render_template("base.html", title=escape(title), content=content)

    def do_GET(self) -> None:  # noqa: N802 - required HTTP handler method
        parsed = urlparse(self.path)
        if parsed.path == "/":
            content = self._home()
            title = "Banking System"
        elif parsed.path == "/report":
            params = parse_qs(parsed.query)
            now = datetime.now(timezone.utc)
            try:
                year = int(params.get("year", [str(now.year)])[0])
                month = int(params.get("month", [str(now.month)])[0])
                summaries = self.bank.monthly_summary(year, month)
                report_rows = "".join(
                    "<tr><td><span class='badge blue'>" + item.currency.value + "</span></td><td>"
                    + f"{item.deposits.amount:,.2f}" + "</td><td>"
                    + f"{item.withdrawals.amount:,.2f}" + "</td><td class='primary-cell'>"
                    + f"{item.net.amount:,.2f}" + "</td><td>" + str(item.transaction_count) + "</td></tr>"
                    for item in summaries
                )
                if not report_rows:
                    report_rows = "<tr><td class='empty-state' colspan='5'>No transactions recorded for this month.</td></tr>"
                content = render_template(
                    "report.html", year=str(year), month=str(month),
                    period=escape(datetime(year, month, 1).strftime("%B %Y")),
                    transaction_count=str(sum(item.transaction_count for item in summaries)),
                    currency_count=str(len(summaries)), report_rows=report_rows,
                )
                title = "Monthly Report"
            except (ValueError, TypeError) as exc:
                self._reply(self._page("Monthly Report", self._error(exc)), 400)
                return
        elif parsed.path == "/analytics":
            content = self._analytics()
            title = "Analytics"
        else:
            self._reply(self._page("Not found", "<p>Page not found.</p>"), 404)
            return
        self._reply(self._page(title, content))

    def do_POST(self) -> None:  # noqa: N802 - required HTTP handler method
        parsed = urlparse(self.path)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size > 100_000:
                raise ValueError("request body is too large")
            data = parse_qs(self.rfile.read(size).decode("utf-8"))
            if parsed.path == "/customers":
                self.bank.register_customer(self._new_customer(data))
            elif parsed.path == "/accounts":
                self.bank.register_account(self._new_account(data))
            elif parsed.path == "/transactions":
                self._add_transaction(data)
            elif parsed.path.startswith("/customers/") and parsed.path.endswith("/update"):
                customer_id = UUID(parsed.path.split("/")[2])
                self.bank.update_customer(customer_id, name=self._field(data, "name"), email=self._field(data, "email"))
            elif parsed.path.startswith("/accounts/") and parsed.path.endswith("/delete"):
                self.bank.remove_account(UUID(parsed.path.split("/")[2]))
            else:
                self._reply(self._page("Not found", "<p>Route not found.</p>"), 404)
                return
            self.bank.save(self.data_path)
            self.send_response(303)
            self.send_header("Location", "/")
            self.end_headers()
        except (ValueError, TypeError, KeyError, InvalidOperation) as exc:
            self._reply(self._page("Invalid request", self._error(exc)), 400)
        except (OSError, PersistenceError, InsufficientFundsError, LimitExceededError) as exc:
            self._reply(self._page("Operation error", self._error(exc)), 500)

    @staticmethod
    def _error(exc: Exception) -> str:
        return '<p class="error">' + escape(str(exc)) + "</p>"

    @staticmethod
    def _field(data: dict[str, list[str]], key: str) -> str:
        result = data.get(key, [""])[0].strip()
        if not result:
            raise ValueError(f"{key} is required")
        return result

    def _new_customer(self, data: dict[str, list[str]]) -> Customer:
        return Customer(self._field(data, "name"), self._field(data, "email"))

    def _new_account(self, data: dict[str, list[str]]) -> Account:
        owner_id = UUID(self._field(data, "owner_id"))
        currency = Currency[self._field(data, "currency").upper()]
        kind = self._field(data, "account_type")
        if kind == "savings":
            rate = Decimal(data.get("monthly_interest_rate", ["0.005"])[0])
            return SavingsAccount(owner_id, currency, monthly_interest_rate=rate)
        if kind == "checking":
            limit = Decimal(data.get("withdrawal_limit", ["1000"])[0])
            return CheckingAccount(owner_id, currency, withdrawal_limit=Money(limit, currency))
        raise ValueError("account_type must be savings or checking")

    def _add_transaction(self, data: dict[str, list[str]]) -> None:
        account_id = UUID(self._field(data, "account_id"))
        account = next((item for item in self.bank.accounts if item.account_id == account_id), None)
        if account is None:
            raise ValueError("account was not found")
        amount = Money(Decimal(self._field(data, "amount")), account.currency)
        operation = self._field(data, "operation")
        description = data.get("description", [""])[0].strip()
        if operation == "deposit":
            account.deposit(amount, description)
        elif operation == "withdraw":
            account.withdraw(amount, description)
        else:
            raise ValueError("operation must be deposit or withdraw")

    def _home(self) -> str:
        customer_rows = "".join(
            "<tr><td class='primary-cell'>" + escape(customer.name) + "</td><td>" + escape(customer.email)
            + "</td><td><span class='sub-cell' title='" + escape(str(customer.customer_id), quote=True) + "'>"
            + escape(str(customer.customer_id)[:8]) + "…</span></td><td><form class='inline-form' method='post' action='/customers/"
            + escape(str(customer.customer_id)) + "/update'><input aria-label='Update customer name' name=name value='"
            + escape(customer.name, quote=True) + "'><input name=email value='"
            + escape(customer.email, quote=True) + "'><button class='btn btn-secondary'>Save</button></form></td></tr>"
            for customer in self.bank.customers
        ) or "<tr><td class='empty-state' colspan='4'><span class='empty-icon'>♙</span><span class='empty-copy'>No customers yet. Add one below to get started.</span></td></tr>"
        owners = {customer.customer_id: customer.name for customer in self.bank.customers}
        account_rows = "".join(
            "<tr><td class='primary-cell'>" + escape(str(account.account_id)[:8]) + "…<span class='sub-cell'>"
            + escape(owners.get(account.owner_id, "Unknown customer")) + "</span></td><td><span class='badge'>"
            + escape(type(account).__name__.replace("Account", "")) + "</span></td><td><span class='badge blue'>"
            + escape(account.currency.value) + "</span></td><td class='primary-cell'>"
            + escape(account.display_balance().replace("Balance: ", "")) + "</td><td>"
            + str(len(account.transactions)) + "</td><td><form method='post' action='/accounts/"
            + escape(str(account.account_id)) + "/delete'><button class='btn btn-danger'>Remove</button></form></td></tr>"
            for account in self.bank.accounts
        ) or "<tr><td class='empty-state' colspan='6'><span class='empty-icon'>▣</span><span class='empty-copy'>No accounts yet. Create a customer, then open an account.</span></td></tr>"
        customer_options = "".join(
            "<option value='" + escape(str(item.customer_id)) + "'>" + escape(item.name) + "</option>"
            for item in self.bank.customers
        )
        account_options = "".join(
            "<option value='" + escape(str(item.account_id)) + "'>" + escape(type(item).__name__)
            + " " + escape(item.currency.value) + " - " + escape(item.display_balance()) + "</option>"
            for item in self.bank.accounts
        )
        currency_options = "".join("<option>" + item.value + "</option>" for item in Currency)
        content = Template((TEMPLATE_DIR / "index.html").read_text(encoding="utf-8"))
        return content.substitute(
            customer_rows=customer_rows, account_rows=account_rows,
            customer_options=customer_options, account_options=account_options,
            currency_options=currency_options, bank_name=escape(self.bank.name),
            customer_count=str(len(self.bank.customers)), account_count=str(len(self.bank.accounts)),
            transaction_count=str(sum(len(item.transactions) for item in self.bank.accounts)),
        )

    def _analytics(self) -> str:
        ranking = "".join(
            "<tr><td><span class='badge'>#" + str(index) + "</span></td><td class='primary-cell'>"
            + escape(str(account.account_id)[:8]) + "…<span class='sub-cell'>"
            + escape(type(account).__name__.replace("Account", "")) + " account</span></td><td><span class='badge blue'>"
            + escape(account.currency.value) + "</span></td><td class='primary-cell'>" + str(count) + "</td></tr>"
            for index, (account, count) in enumerate(self.bank.top_accounts_by_transaction_volume(), start=1)
        ) or "<tr><td class='empty-state' colspan='4'>No account activity yet.</td></tr>"
        alerts_found = detect_suspicious_activity(self.bank.accounts, FRAUD_RULES)
        alerts = "".join(
            "<article class='alert-card" + (" is-large" if alert.rule == "large_withdrawal" else "")
            + "'><span class='alert-symbol'>! </span><div><h3 class='alert-title'>"
            + escape(alert.rule.replace("_", " ").title()) + "</h3><p class='alert-text'>"
            + escape(alert.explanation) + " Account " + escape(str(alert.account_id)[:8]) + "…</p></div></article>"
            for alert in alerts_found
        ) or "<div class='report-empty'>No configured review rules were triggered.</div>"
        return render_template(
            "analytics.html", ranking=ranking, alerts=alerts,
            account_count=str(len(self.bank.accounts)),
            transaction_count=str(sum(len(item.transactions) for item in self.bank.accounts)),
            alert_count=str(len(alerts_found)),
        )


def create_handler(bank: Bank, data_path: str | Path) -> type[BankingRequestHandler]:
    """Wire app dependencies without embedding startup logic in the handler."""

    class ConfiguredHandler(BankingRequestHandler):
        pass

    ConfiguredHandler.bank = bank
    ConfiguredHandler.data_path = Path(data_path)
    return ConfiguredHandler
