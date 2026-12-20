from fastlang.core.errors import AppError


class DailyLimitReached(AppError):
    def __init__(self, retry_after: int) -> None:
        super().__init__(
            429,
            "daily_limit_reached",
            "You have used all of today's messages. Come back tomorrow.",
            headers={"Retry-After": str(retry_after)},
        )


class UsageUnavailable(AppError):
    def __init__(self) -> None:
        super().__init__(503, "usage_unavailable", "Chat is unavailable. Try again soon.")
