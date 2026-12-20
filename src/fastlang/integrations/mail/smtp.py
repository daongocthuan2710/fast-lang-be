import smtplib
import ssl
from email.message import EmailMessage

from fastapi.concurrency import run_in_threadpool

from fastlang.core.config import Settings


class SmtpMailer:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def send_password_reset(self, to: str, link: str) -> None:
        minutes = int(self._settings.reset_token_ttl.total_seconds() // 60)
        message = EmailMessage()
        message["From"] = self._settings.mail_from
        message["To"] = to
        message["Subject"] = "Reset your Fast Lang password"
        message.set_content(
            f"Open this link to choose a new password:\n\n{link}\n\n"
            f"It works once and expires in {minutes} minutes.\n"
            "If you did not ask for this, you can ignore this email."
        )
        await run_in_threadpool(self._send, message)

    def _send(self, message: EmailMessage) -> None:
        s = self._settings
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
            if s.smtp_starttls:
                smtp.starttls(context=ssl.create_default_context())
            if s.smtp_username:
                smtp.login(s.smtp_username, s.smtp_password)
            smtp.send_message(message)
