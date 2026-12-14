from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass
class ToolUse:
    id: str
    name: str
    args: dict[str, Any]
    signature: Any = None


@dataclass
class ToolResult:
    id: str
    content: Any
    is_error: bool = False


@dataclass
class Message:
    role: str
    text: str | None = None
    tool_uses: list[ToolUse] = field(default_factory=list)
    tool_results: list[ToolResult] = field(default_factory=list)


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    cached_tokens: int = 0


@dataclass
class Turn:
    text: str = ""
    tool_uses: list[ToolUse] = field(default_factory=list)
    truncated: bool = False
    usage: Usage | None = None
    response_model: str | None = None
    finish_reason: str | None = None


class LLMProvider(Protocol):
    def converse(
        self,
        system: str,
        messages: list[Message],
        tools: list[ToolSpec],
        force: str | None = None,
    ) -> Turn: ...


class EmbeddingProvider(Protocol):
    def embed(self, text: str) -> list[float]: ...
