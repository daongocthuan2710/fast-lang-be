from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass(frozen=True)
class LlmMessage:
    role: Literal["user", "assistant"]
    content: str


@dataclass(frozen=True)
class Started:
    """The provider accepted the request, so the input is billed from here on."""

    input_tokens: int


@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass(frozen=True)
class Finished:
    stop: Literal["end", "length", "refusal"]
    input_tokens: int
    output_tokens: int


type LlmEvent = Started | TextDelta | Finished


class LlmError(Exception):
    """The provider could not answer. Its message is for the log, not for users."""


class LlmClient(Protocol):
    @property
    def model(self) -> str: ...

    def stream(
        self, *, system: str, messages: Sequence[LlmMessage], max_tokens: int
    ) -> AsyncGenerator[LlmEvent]:
        """Yields Started, then any number of TextDelta, then Finished. Raises LlmError.

        Closing the generator, or cancelling the task that reads it, stops the provider too.
        """
        ...

    async def aclose(self) -> None: ...
