"""Fake chat model for tests.

It never uses the network. Replies are scripted in advance as plain text, a tool
call, an AIMessage, a list of tool calls, or a function that receives the messages.
It records every list of messages it receives and supports `bind_tools` so it can
be used with `create_agent`. For structured output it returns scripted objects.
"""

from __future__ import annotations

from typing import Any, Callable, Sequence

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from qdrant_client import QdrantClient


def fake_embeddings() -> DeterministicFakeEmbedding:
    """Fake embeddings for tests: same text -> same numbers, no network (P4)."""
    return DeterministicFakeEmbedding(size=64)


def memory_qdrant() -> QdrantClient:
    """In-memory Qdrant client for tests; gone after the test (P4)."""
    return QdrantClient(":memory:")

ScriptedReply = (
    str
    | dict[str, Any]
    | list[dict[str, Any]]
    | AIMessage
    | Callable[[list[BaseMessage]], Any]
)


class FakeChatModel(BaseChatModel):
    """A scripted chat model that works inside `create_agent`."""

    responses: list[Any] = []
    structured_responses: list[Any] = []
    received: list[list[BaseMessage]] = []
    structured_inputs: list[Any] = []
    bound_tool_names: list[list[str]] = []
    cursor: int = 0
    structured_cursor: int = 0

    def __init__(
        self,
        responses: Sequence[ScriptedReply] | ScriptedReply | None = None,
        *,
        structured: Sequence[Any] | Any | None = None,
        **kwargs: Any,
    ) -> None:
        if responses is None:
            response_list: list[Any] = []
        elif isinstance(responses, (str, dict, AIMessage)) or callable(responses):
            response_list = [responses]
        else:
            response_list = list(responses)

        if structured is None:
            structured_list: list[Any] = []
        elif isinstance(structured, (list, tuple)):
            structured_list = list(structured)
        else:
            structured_list = [structured]

        super().__init__(
            responses=response_list,
            structured_responses=structured_list,
            **kwargs,
        )

    @property
    def _llm_type(self) -> str:
        return "fake-chat-model"

    @property
    def call_count(self) -> int:
        """How many times the model was asked for a normal reply."""
        return len(self.received)

    def bind_tools(
        self,
        tools: Sequence[Any],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> "FakeChatModel":
        """Accept LangChain tools; the fake model decides from its script."""
        names: list[str] = []
        for tool in tools:
            if isinstance(tool, dict):
                name = tool.get("name") or tool.get("function", {}).get("name")
            else:
                name = getattr(tool, "name", None) or getattr(tool, "__name__", None)
            if name:
                names.append(str(name))
        self.bound_tool_names.append(names)
        return self

    def _next_response(self, messages: list[BaseMessage]) -> Any:
        if self.cursor >= len(self.responses):
            raise RuntimeError(
                "FakeChatModel has no scripted replies left. "
                f"It was called {self.cursor + 1} time(s)."
            )
        item = self.responses[self.cursor]
        self.cursor += 1
        if callable(item) and not isinstance(item, (str, dict, AIMessage)):
            item = item(list(messages))
        return item

    def _to_ai_message(self, item: Any) -> AIMessage:
        if isinstance(item, AIMessage):
            ai_message = item.model_copy(deep=True)
            if not ai_message.tool_calls:
                return ai_message
            return self._with_tool_call_ids(ai_message)

        if isinstance(item, str):
            return AIMessage(content=item)

        if isinstance(item, list):
            tool_calls = [
                self._tool_call(call, index) for index, call in enumerate(item)
            ]
            return AIMessage(content="", tool_calls=tool_calls)

        if isinstance(item, dict):
            if "tool_calls" in item:
                tool_calls = [
                    self._tool_call(call, index)
                    for index, call in enumerate(item["tool_calls"])
                ]
                return AIMessage(content=item.get("content", ""), tool_calls=tool_calls)
            if "name" in item and "args" in item:
                return AIMessage(content="", tool_calls=[self._tool_call(item, 0)])
            if "content" in item:
                return AIMessage(content=item["content"])
            raise TypeError(f"Cannot understand scripted reply dict: {item!r}")

        raise TypeError(f"Cannot understand scripted reply: {item!r}")

    def _tool_call(self, call: dict[str, Any], index: int) -> dict[str, Any]:
        tool_call = {
            "name": call["name"],
            "args": call.get("args", {}),
            "id": call.get("id") or f"call_{self.cursor}_{index}",
            "type": "tool_call",
        }
        return tool_call

    def _with_tool_call_ids(self, message: AIMessage) -> AIMessage:
        fixed_calls = []
        for index, call in enumerate(message.tool_calls):
            fixed = dict(call)
            fixed.setdefault("id", f"call_{self.cursor}_{index}")
            fixed.setdefault("type", "tool_call")
            fixed_calls.append(fixed)
        return message.model_copy(update={"tool_calls": fixed_calls})

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.received.append(list(messages))
        item = self._next_response(messages)
        ai_message = self._to_ai_message(item)
        return ChatResult(generations=[ChatGeneration(message=ai_message)])

    def with_structured_output(
        self,
        schema: Any,
        *,
        include_raw: bool = False,
        **kwargs: Any,
    ) -> Any:
        """Return a runnable that gives the next scripted structured object."""

        def _parse(input_value: Any) -> Any:
            self.structured_inputs.append(input_value)
            if self.structured_cursor >= len(self.structured_responses):
                raise RuntimeError(
                    "FakeChatModel has no scripted structured replies left."
                )
            item = self.structured_responses[self.structured_cursor]
            self.structured_cursor += 1
            if callable(item) and not isinstance(item, (dict, BaseMessage)):
                item = item(input_value)
            if isinstance(item, schema):
                parsed = item
            elif isinstance(item, dict):
                parsed = schema(**item)
            elif hasattr(schema, "model_validate"):
                parsed = schema.model_validate(item)
            else:
                parsed = item
            if include_raw:
                return {
                    "raw": AIMessage(content=str(parsed)),
                    "parsed": parsed,
                    "parsing_error": None,
                }
            return parsed

        return RunnableLambda(_parse)
