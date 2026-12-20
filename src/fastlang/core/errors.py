from collections.abc import Mapping


class AppError(Exception):
    """An expected failure. main.py turns it into {"code", "message"} with this status."""

    def __init__(
        self, status: int, code: str, message: str, *, headers: Mapping[str, str] | None = None
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.headers = dict(headers or {})
