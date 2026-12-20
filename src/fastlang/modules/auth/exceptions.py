from fastlang.core.errors import AppError


class GoogleError(Exception):
    """Google's answer could not be trusted. The router turns it into a redirect."""


class BadOrigin(AppError):
    def __init__(self) -> None:
        super().__init__(403, "bad_origin", "This origin is not allowed.")


class NotSignedIn(AppError):
    def __init__(self) -> None:
        super().__init__(401, "not_signed_in", "Please sign in.")


class InvalidCredentials(AppError):
    def __init__(self) -> None:
        super().__init__(401, "invalid_credentials", "Email or password is incorrect.")


class InvalidSession(AppError):
    def __init__(self) -> None:
        super().__init__(401, "invalid_session", "Please sign in again.")


class RefreshInProgress(AppError):
    def __init__(self) -> None:
        super().__init__(409, "refresh_in_progress", "Already refreshed. Try again.")


class EmailTaken(AppError):
    def __init__(self) -> None:
        super().__init__(409, "email_taken", "An account with this email already exists.")


class TooManyAttempts(AppError):
    def __init__(self, retry_after: int) -> None:
        super().__init__(
            429,
            "too_many_attempts",
            "Too many failed attempts. Try later.",
            headers={"Retry-After": str(retry_after)},
        )


class SignInUnavailable(AppError):
    def __init__(self) -> None:
        super().__init__(503, "unavailable", "Sign-in is unavailable. Try again soon.")


class InvalidResetToken(AppError):
    def __init__(self) -> None:
        super().__init__(400, "invalid_reset_token", "This reset link is invalid or has expired.")


class GoogleDisabled(AppError):
    def __init__(self) -> None:
        super().__init__(503, "google_disabled", "Google sign-in is not configured.")


class GoogleEmailUnverified(AppError):
    def __init__(self) -> None:
        super().__init__(403, "google_email_unverified", "Verify your email with Google first.")


class UsePassword(AppError):
    def __init__(self) -> None:
        super().__init__(409, "use_password", "Sign in to this account with your password.")
