import math
from typing import Any

from google import genai
from google.genai import types

from app.config import settings
from app.providers.base import Message, ToolSpec, ToolUse, Turn, Usage

_ROLE = {"assistant": "model"}
_DROP_KEYS = {"default", "title", "additionalProperties", "$schema"}


def _client(purpose: str) -> genai.Client:
    if not settings.gemini_api_key:
        raise RuntimeError(f"GEMINI_API_KEY is required with {purpose}")
    return genai.Client(api_key=settings.gemini_api_key)


def _clean_schema(node: Any) -> Any:
    if isinstance(node, dict):
        out: dict[str, Any] = {}
        for key, value in node.items():
            if key in _DROP_KEYS:
                continue
            if key == "type" and isinstance(value, str):
                out[key] = value.upper()
            else:
                out[key] = _clean_schema(value)
        return out
    if isinstance(node, list):
        return [_clean_schema(item) for item in node]
    return node


def _name_by_id(messages: list[Message]) -> dict[str, str]:
    return {use.id: use.name for m in messages for use in m.tool_uses}


def _to_gemini_content(message: Message, names: dict[str, str]) -> types.Content:
    parts: list[types.Part] = []
    if message.text:
        parts.append(types.Part(text=message.text))
    for use in message.tool_uses:
        parts.append(
            types.Part(
                function_call=types.FunctionCall(name=use.name, args=use.args),
                thought_signature=use.signature,
            )
        )
    for result in message.tool_results:
        parts.append(
            types.Part(
                function_response=types.FunctionResponse(
                    name=names.get(result.id, result.id),
                    response={"result": result.content},
                )
            )
        )
    return types.Content(role=_ROLE.get(message.role, message.role), parts=parts)


def _usage(response: Any) -> Usage | None:
    meta = getattr(response, "usage_metadata", None)
    if meta is None:
        return None
    thoughts = meta.thoughts_token_count or 0
    return Usage(
        input_tokens=meta.prompt_token_count or 0,
        output_tokens=(meta.candidates_token_count or 0) + thoughts,
        reasoning_tokens=thoughts,
        cached_tokens=meta.cached_content_token_count or 0,
    )


class GeminiProvider:
    provider = "gcp.gemini"

    def __init__(self) -> None:
        self.client = _client("LLM_PROVIDER=gemini")
        self.model = settings.gemini_model

    def converse(
        self,
        system: str,
        messages: list[Message],
        tools: list[ToolSpec],
        force: str | None = None,
    ) -> Turn:
        names = _name_by_id(messages)
        response = self.client.models.generate_content(
            model=self.model,
            contents=[_to_gemini_content(m, names) for m in messages],
            config=types.GenerateContentConfig(
                system_instruction=system,
                max_output_tokens=settings.max_tokens,
                tools=[
                    types.Tool(
                        function_declarations=[
                            types.FunctionDeclaration(
                                name=tool.name,
                                description=tool.description,
                                parameters=_clean_schema(tool.input_schema),
                            )
                            for tool in tools
                        ]
                    )
                ],
                automatic_function_calling=types.AutomaticFunctionCallingConfig(
                    disable=True
                ),
                tool_config=types.ToolConfig(
                    function_calling_config=types.FunctionCallingConfig(
                        mode=types.FunctionCallingConfigMode.ANY,
                        allowed_function_names=[force],
                    )
                )
                if force
                else None,
            ),
        )
        usage = _usage(response)
        response_model = getattr(response, "model_version", None)
        candidates = response.candidates or []
        if not candidates:
            return Turn(usage=usage, response_model=response_model)
        candidate = candidates[0]
        finish = candidate.finish_reason
        turn = Turn(
            truncated=finish == types.FinishReason.MAX_TOKENS,
            usage=usage,
            response_model=response_model,
            finish_reason=getattr(finish, "name", None) or (str(finish) if finish else None),
        )
        parts = candidate.content.parts if candidate.content else None
        for part in parts or []:
            if part.text:
                turn.text += part.text
            elif part.function_call:
                call = part.function_call
                turn.tool_uses.append(
                    ToolUse(
                        id=f"{call.name}:{len(turn.tool_uses)}",
                        name=call.name,
                        args=dict(call.args or {}),
                        signature=part.thought_signature,
                    )
                )
        return turn


class GeminiEmbedder:
    def __init__(self) -> None:
        self.client = _client("EMBEDDING_PROVIDER=gemini")
        self.model = settings.gemini_embedding_model

    def embed(self, text: str) -> list[float]:
        response = self.client.models.embed_content(
            model=self.model,
            contents=text,
            config=types.EmbedContentConfig(
                output_dimensionality=settings.embedding_dims
            ),
        )
        values = response.embeddings[0].values
        norm = math.sqrt(sum(v * v for v in values)) or 1.0
        return [v / norm for v in values]
