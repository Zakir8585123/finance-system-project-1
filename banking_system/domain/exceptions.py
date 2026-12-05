"""Expected domain and persistence failures."""


class BankingError(Exception):
    """Base class for expected banking failures."""


class InsufficientFundsError(BankingError, ValueError):
    """A withdrawal would make an account balance negative."""


class LimitExceededError(BankingError, ValueError):
    """An account policy limit would be exceeded."""


class InvalidAmountError(BankingError, ValueError):
    """An amount is invalid or incompatible with the operation."""


class PersistenceError(BankingError):
    """Persisted data cannot be safely read or written."""
