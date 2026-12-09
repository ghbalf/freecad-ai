"""Does the fixed part of a request fit the context? (#158)

System prompt and tool schemas go out with every request, so compacting
the conversation can't make them smaller. Checked against the profile's
"Compact above" setting and, for local servers that report it, against
the context the server actually loaded.
"""

import json

from ..i18n import translate


def estimate_tokens(part) -> int:
    """Rough estimate (chars / 4), as Conversation.estimated_tokens does."""
    if not part:
        return 0
    if not isinstance(part, str):
        part = json.dumps(part, ensure_ascii=False)
    return len(part) // 4


def fixed_part_warning(system_prompt: str, tools, window: int) -> str | None:
    """The warning text, or None if prompt + tools fit ``window``.

    Output tokens are left out: ``window`` is the compaction trigger and
    often set well below the model's real limit, so counting them would
    warn people whose requests work (e.g. the old 20,000 default).
    """
    prompt, tool_tokens = estimate_tokens(system_prompt), estimate_tokens(tools)
    total = prompt + tool_tokens
    if total <= window:
        return None
    msg = translate(
        "ChatDockWidget",
        "⚠ The system prompt (~{prompt} tokens) and tool definitions "
        "(~{tools}) add up to ~{total} tokens before any chat, more than "
        "this profile's \"Compact above\" setting ({window}). If that is "
        "your model's real context size, requests may fail or be cut off. "
        "Use a larger context on the server; if it is already larger, "
        "raise \"Compact above\".")
    if tool_tokens:
        msg += " " + translate(
            "ChatDockWidget",
            "Tool Reranking in AI Settings sends fewer tools.")
    return msg.format(prompt=prompt, tools=tool_tokens, total=total,
                      window=window)


def loaded_context_case(system_prompt: str, tools, window: int,
                        loaded: int | None) -> str | None:
    """Which loaded-context warning applies: ``"fixed"`` (prompt + tools
    don't fit), ``"window"`` (the chat can outgrow it before compaction)
    or None."""
    if not loaded:
        return None
    if estimate_tokens(system_prompt) + estimate_tokens(tools) > loaded:
        return "fixed"
    return "window" if window > loaded else None


def loaded_context_warning(system_prompt: str, tools, window: int,
                           loaded: int | None) -> str | None:
    """The warning text, or None, for the context the server loaded.

    ``loaded`` is what a local server reports it runs the model with
    (``LLMClient.loaded_context``); None means it didn't say.
    """
    case = loaded_context_case(system_prompt, tools, window, loaded)
    if case is None:
        return None
    total = estimate_tokens(system_prompt) + estimate_tokens(tools)
    if case == "fixed":
        msg = translate(
            "ChatDockWidget",
            "⚠ The server runs this model with a context of {loaded} tokens, "
            "but the system prompt and tool definitions alone need ~{total}. "
            "Requests will fail or be cut off.")
    else:
        msg = translate(
            "ChatDockWidget",
            "⚠ The server runs this model with a context of {loaded} tokens, "
            "less than this profile's \"Compact above\" setting ({window}), "
            "so the chat can overflow before it is compacted. Lower "
            "\"Compact above\" or raise the server's context.")
    msg += " " + translate(
        "ChatDockWidget",
        "To raise it: Ollama OLLAMA_CONTEXT_LENGTH (or num_ctx in a "
        "Modelfile), llama.cpp -c, vLLM --max-model-len, LM Studio the "
        "model's context length when loading.")
    return msg.format(loaded=loaded, total=total, window=window)
