from typing import Any


class NotFound(Exception):
    pass


class Refused(Exception):
    """A request that would break a rule. Nothing has been written."""

    def __init__(self, message: str, reasons: list[str], **details: Any) -> None:
        super().__init__(message)
        self.reasons = reasons
        self.details = details
