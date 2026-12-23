from __future__ import annotations


class IngredientGuardError(Exception):
    """Base error. `hint` is a user-facing remediation suggestion."""

    exit_code = 1

    def __init__(self, message: str, hint: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint

    def to_dict(self) -> dict:
        return {"type": type(self).__name__, "message": self.message, "hint": self.hint}


class InputError(IngredientGuardError):
    exit_code = 2


class DatasetError(IngredientGuardError):
    exit_code = 3


class NetworkError(IngredientGuardError):
    exit_code = 4
