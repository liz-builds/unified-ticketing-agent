from __future__ import annotations

from typing import Any

import litellm


async def chat_completion(
    *,
    model: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    tool_choice: str = "auto",
    api_base: str | None = None,
) -> Any:
    """OpenAI-shaped chat completion via LiteLLM (any supported provider / model id)."""
    kwargs: dict[str, Any] = {
        "model": model.strip(),
        "messages": messages,
        "tools": tools,
        "tool_choice": tool_choice,
    }
    if api_base:
        kwargs["api_base"] = api_base.rstrip("/")
    return await litellm.acompletion(**kwargs)
