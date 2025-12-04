from __future__ import annotations

from typing import Literal, List

from pydantic import BaseModel


RoleType = Literal["system", "user", "assistant"]


class ChatMessage(BaseModel):
    role: RoleType
    content: str


class ChatCompletionChoice(BaseModel):
    index: int | None = None
    message: ChatMessage


class ChatCompletionResponse(BaseModel):
    choices: List[ChatCompletionChoice]
