from typing import Protocol


class Mailer(Protocol):
    async def send_password_reset(self, to: str, link: str) -> None: ...
