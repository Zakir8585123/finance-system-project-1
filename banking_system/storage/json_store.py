"""Small JSON persistence adapter with explicit missing/corrupt handling."""

from json import JSONDecodeError, dumps, loads
from pathlib import Path
from typing import Any
from ..domain.exceptions import PersistenceError


class JSONStore:
    def read(self, path: str | Path) -> dict[str, Any] | None:
        target = Path(path)
        try:
            data = loads(target.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, UnicodeError, JSONDecodeError) as exc:
            raise PersistenceError(f"could not load JSON data: {exc}") from exc
        if not isinstance(data, dict):
            raise PersistenceError("JSON root must be an object")
        return data

    def write(self, path: str | Path, data: dict[str, Any]) -> None:
        target = Path(path)
        temporary = target.with_name(target.name + ".tmp")
        try:
            temporary.write_text(dumps(data, indent=2), encoding="utf-8")
            temporary.replace(target)
        except OSError as exc:
            raise PersistenceError(f"could not save JSON data: {exc}") from exc
