from typing import Annotated

from fastapi import Depends, Request

from fastlang.integrations.llm.base import LlmClient


def get_llm(request: Request) -> LlmClient:
    return request.app.state.llm


LlmDep = Annotated[LlmClient, Depends(get_llm)]
