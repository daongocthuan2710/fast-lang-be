import logging

log = logging.getLogger("uvicorn.error")


class ConsoleMailer:
    """Development only: prints the link instead of sending it. See Settings.check_production."""

    async def send_password_reset(self, to: str, link: str) -> None:
        log.warning("SMTP_HOST is empty. Password reset link for %s: %s", to, link)
