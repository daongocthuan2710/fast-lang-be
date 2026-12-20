from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

TITLE_LENGTH = 60


class MessageStatus(StrEnum):
    COMPLETE = "complete"
    TRUNCATED = "truncated"  # reached the length limit
    STOPPED = "stopped"  # the user pressed stop or left
    FAILED = "failed"


@dataclass(frozen=True)
class HistoryMessage:
    role: Literal["user", "assistant"]
    content: str


def title_from(message: str) -> str:
    """A conversation is named after its first message."""
    words = " ".join(message.split())
    if len(words) <= TITLE_LENGTH:
        return words
    cut = words[:TITLE_LENGTH]
    # Cut at a word, unless the text has no spaces to cut at.
    return (cut.rsplit(" ", 1)[0] if " " in cut else cut) + "…"


def select_history(
    messages: Sequence[HistoryMessage], max_tokens: int, count_tokens: Callable[[str], int]
) -> list[HistoryMessage]:
    """The newest messages that fit, oldest first. The last one is always kept."""
    kept: list[HistoryMessage] = []
    used = 0
    for message in reversed(messages):
        if not message.content:
            continue  # an answer that stopped before its first word
        used += count_tokens(message.content)
        if kept and used > max_tokens:
            break
        kept.append(message)
    # A conversation sent to the model has to start with the user.
    while kept and kept[-1].role != "user":
        kept.pop()
    return kept[::-1]
