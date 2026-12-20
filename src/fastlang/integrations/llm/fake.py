import asyncio
import re
from collections.abc import AsyncGenerator, Sequence

from fastlang.integrations.llm.base import Finished, LlmEvent, LlmMessage, Started, TextDelta
from fastlang.integrations.llm.tokens import estimate_tokens

ANSWER = """\
Đây là **câu trả lời mẫu**, vì API chưa có `ANTHROPIC_API_KEY`. Nội dung luôn giống nhau.

| Tiêu chí Writing | Giám khảo xem gì |
| --- | --- |
| Task Response | Trả lời đúng và đủ câu hỏi |
| Coherence and Cohesion | Bố cục và cách nối ý |
| Lexical Resource | Vốn từ và độ chính xác |
| Grammatical Range and Accuracy | Đa dạng cấu trúc, ít lỗi |

Bạn muốn luyện tiêu chí nào trước?
"""


class FakeLlm:
    """Always gives the same answer, word by word. For tests and for running without a key."""

    model = "fake"

    def __init__(self, answer: str = ANSWER, delay: float = 0.03) -> None:
        self._answer = answer
        self._delay = delay

    async def stream(
        self, *, system: str, messages: Sequence[LlmMessage], max_tokens: int
    ) -> AsyncGenerator[LlmEvent]:
        input_tokens = estimate_tokens(system) + sum(estimate_tokens(m.content) for m in messages)
        yield Started(input_tokens)
        for word in re.findall(r"\s*\S+\s*", self._answer):
            await asyncio.sleep(self._delay)
            yield TextDelta(word)
        yield Finished("end", input_tokens, estimate_tokens(self._answer))

    async def aclose(self) -> None:
        pass
