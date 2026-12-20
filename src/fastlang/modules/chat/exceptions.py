from fastlang.core.errors import AppError


class ConversationNotFound(AppError):
    """Also for someone else's conversation, so ids reveal nothing."""

    def __init__(self) -> None:
        super().__init__(404, "conversation_not_found", "This conversation does not exist.")
