"""Analytics over bank accounts and their immutable transaction histories."""

from ..domain.account import Account


def top_accounts_by_volume(accounts: tuple[Account, ...], limit: int = 3) -> tuple[tuple[Account, int], ...]:
    """Rank by transaction count, using count as volume across currencies."""

    if not isinstance(limit, int) or limit < 1:
        raise ValueError("limit must be a positive integer")
    ranked = sorted(accounts, key=lambda account: (-len(account.transactions), str(account.account_id)))
    return tuple((account, len(account.transactions)) for account in ranked[:limit])
