from collections.abc import AsyncGenerator, Sequence
from typing import cast

import anthropic
from anthropic.types import MessageParam

from fastlang.core.config import Settings
from fastlang.integrations.llm.base import (
    Finished,
    LlmError,
    LlmEvent,
    LlmMessage,
    Started,
    TextDelta,
)


class AnthropicLlm:
    def __init__(self, settings: Settings) -> None:
        self.model = settings.llm_model
        self._client = anthropic.AsyncAnthropic(
            api_key=settings.anthropic_api_key, timeout=settings.llm_timeout.total_seconds()
        )

    async def stream(
        self, *, system: str, messages: Sequence[LlmMessage], max_tokens: int
    ) -> AsyncGenerator[LlmEvent]:
        params = cast(
            list[MessageParam], [{"role": m.role, "content": m.content} for m in messages]
        )
        try:
            async with self._client.messages.stream(
                model=self.model,
                max_tokens=max_tokens,  # includes the model's thinking
                system=system,
                messages=params,
                # Chat needs a quick first word more than long thinking.
                output_config={"effort": "low"},
            ) as stream:
                async for event in stream:
                    if event.type == "message_start":
                        yield Started(event.message.usage.input_tokens)
                    elif event.type == "text":
                        yield TextDelta(event.text)
                final = await stream.get_final_message()
        except anthropic.APIError as exc:
            # The type name only: the message can quote the conversation.
            raise LlmError(f"{type(exc).__name__} from {self.model}") from exc
        if final.stop_reason == "refusal":
            stop = "refusal"
        elif final.stop_reason == "max_tokens":
            stop = "length"
        else:
            stop = "end"
        yield Finished(stop, final.usage.input_tokens, final.usage.output_tokens)

    async def aclose(self) -> None:
        await self._client.close()
