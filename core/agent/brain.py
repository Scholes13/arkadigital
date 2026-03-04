"""LiteLLM Brain — task-aware LLM routing and completion.

Routes LLM requests to the best model based on task type.
Uses litellm for unified API access to OpenAI, Anthropic, Google, etc.

Supports 5 auth tiers (cheapest first):
  1. antigravity/ — FREE via Google OAuth (Gemini 3, Claude)
  2. codex/ — FREE via ChatGPT Plus/Pro OAuth (GPT-5.x Codex)
  3. github_copilot/ — FREE via GitHub Copilot subscription (OAuth device flow)
  4. gemini/ — FREE tier via Google AI Studio API key
  5. gpt-4o / claude-* — Paid API keys (fallback only)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from core.agent.context_window import estimate_tokens

logger = logging.getLogger(__name__)


# Prefixes that indicate custom OAuth providers (handled by oauth_providers.py)
ANTIGRAVITY_PREFIX = "antigravity/"
CODEX_PREFIX = "codex/"


# ---------------------------------------------------------------------------
# Per-model context window limits (tokens)
# ---------------------------------------------------------------------------
# Source: official docs as of March 2026.
#
# Each entry maps a model name (or prefix pattern) to:
#   context_window — total input + output token budget
#   max_output     — max tokens the model can generate in a single response
#
# For safety we leave a ~5 % margin on context_window to account for
# tokenizer differences between our estimator and the real encoder.

@dataclass(frozen=True)
class ModelContextSpec:
    """Token limits for a specific LLM model."""
    context_window: int   # max total tokens (input + output)
    max_output: int       # max output / completion tokens


# Canonical registry — add new models here.
MODEL_CONTEXT_LIMITS: dict[str, ModelContextSpec] = {
    # --- Gemini family (Google) ---
    "gemini-3-flash":                  ModelContextSpec(1_048_576, 65_536),
    "gemini-3-pro":                    ModelContextSpec(1_048_576, 65_536),
    "gemini-3.1-pro":                  ModelContextSpec(1_048_576, 65_536),
    "gemini-3.1-flash-lite":           ModelContextSpec(1_048_576, 65_536),
    "gemini-2.5-flash":                ModelContextSpec(1_048_576, 65_536),
    "gemini-2.5-pro":                  ModelContextSpec(1_048_576, 65_536),
    "gemini-2.0-flash":                ModelContextSpec(1_048_576, 8_192),
    # --- OpenAI GPT-5.x ---
    "gpt-5.2":                         ModelContextSpec(400_000, 128_000),
    "gpt-5.2-codex":                   ModelContextSpec(400_000, 128_000),
    "gpt-5.1":                         ModelContextSpec(400_000, 100_000),
    "gpt-5":                           ModelContextSpec(256_000, 65_536),
    "gpt-5-mini":                      ModelContextSpec(256_000, 65_536),
    "gpt-5-nano":                      ModelContextSpec(256_000, 32_768),
    # --- OpenAI GPT-4 family ---
    "gpt-4o":                          ModelContextSpec(128_000, 16_384),
    "gpt-4o-mini":                     ModelContextSpec(128_000, 16_384),
    "gpt-4.1":                         ModelContextSpec(1_048_576, 32_768),
    "gpt-4-turbo":                     ModelContextSpec(128_000, 4_096),
    # --- OpenAI codex-mini ---
    "codex-mini-latest":               ModelContextSpec(400_000, 128_000),
    # --- Anthropic Claude ---
    "claude-opus-4-6":                 ModelContextSpec(200_000, 128_000),
    "claude-sonnet-4-6":               ModelContextSpec(200_000, 64_000),
    "claude-sonnet-4-20250514":        ModelContextSpec(200_000, 64_000),
    "claude-haiku-4-5":                ModelContextSpec(200_000, 64_000),
    "claude-3-5-sonnet":               ModelContextSpec(200_000, 8_192),
    # --- Antigravity (maps to underlying model) ---
    "antigravity-gemini-3-flash":      ModelContextSpec(1_048_576, 65_536),
    "antigravity-gemini-3-pro-high":   ModelContextSpec(1_048_576, 65_536),
    "antigravity-claude-sonnet-4-6":   ModelContextSpec(200_000, 64_000),
}

# Fallback for any model we don't have in the registry
_DEFAULT_CONTEXT_SPEC = ModelContextSpec(128_000, 16_384)


def get_model_context_spec(model: str) -> ModelContextSpec:
    """Look up the context spec for *model*.

    Strips known prefixes (``antigravity/``, ``codex/``, ``gemini/``,
    ``github_copilot/``) to find the base model name, then tries
    progressively shorter prefixes for fuzzy matching.

    Falls back to a conservative 128 K / 16 K spec if unknown.
    """
    # Strip provider prefixes
    base = model
    for prefix in (ANTIGRAVITY_PREFIX, CODEX_PREFIX, "gemini/", "github_copilot/"):
        if base.startswith(prefix):
            base = base[len(prefix):]
            break

    # Exact match
    if base in MODEL_CONTEXT_LIMITS:
        return MODEL_CONTEXT_LIMITS[base]

    # Try progressively shorter prefixes (handles snapshot suffixes like
    # "gemini-2.5-flash-preview-09-2025" → "gemini-2.5-flash")
    parts = base.split("-")
    for i in range(len(parts) - 1, 0, -1):
        candidate = "-".join(parts[:i])
        if candidate in MODEL_CONTEXT_LIMITS:
            return MODEL_CONTEXT_LIMITS[candidate]

    logger.debug(
        "No context spec for model '%s' — using default %s",
        model,
        _DEFAULT_CONTEXT_SPEC,
    )
    return _DEFAULT_CONTEXT_SPEC


def _is_quota_exhausted(exc: Exception) -> bool:
    """Check whether *exc* is a quota/pool exhaustion error.

    Catches both :class:`AntigravityQuotaExhausted` (single-account quota)
    and :class:`AllAccountsExhausted` (all accounts in pool exhausted).

    We import lazily to avoid circular-import issues and to keep the module
    importable even when ``core.agent.oauth_providers`` is not installed.
    """
    try:
        from core.agent.oauth_providers import AntigravityQuotaExhausted
        if isinstance(exc, AntigravityQuotaExhausted):
            return True
    except ImportError:
        pass
    try:
        from core.agent.account_pool import AllAccountsExhausted
        if isinstance(exc, AllAccountsExhausted):
            return True
    except ImportError:
        pass
    return False


# ---------------------------------------------------------------------------
# Model routing config
# ---------------------------------------------------------------------------

# Maps task_type → ordered list of models (best first).
#
# Auth cost tiers (cheapest first):
#   1. antigravity/ — FREE via Google OAuth (Gemini 3, Claude Opus/Sonnet).
#      Run `ag-auth login` to authenticate.  See oauth_providers.py.
#   2. codex/ — FREE via ChatGPT Plus/Pro OAuth (GPT-5.x, Codex).
#      Run `codex-auth login` to authenticate.  See oauth_providers.py.
#   3. github_copilot/ — FREE via GitHub Copilot subscription (OAuth device flow).
#      LiteLLM handles auth automatically on first call.
#   4. gemini/ — FREE tier via Google AI Studio API key.
#      Get a free key at https://aistudio.google.com/apikey
#   5. gpt-4o / claude-* — Paid API keys (fallback only).
#
DEFAULT_MODEL_ROUTING: dict[str, list[str]] = {
    "script_writing":       ["antigravity/antigravity-gemini-3-flash", "codex/gpt-5.2-codex", "github_copilot/gpt-4o", "gemini/gemini-2.5-flash", "claude-sonnet-4-20250514"],
    "caption_generation":   ["antigravity/antigravity-gemini-3-flash", "codex/codex-mini-latest", "github_copilot/gpt-4o", "gemini/gemini-2.0-flash", "gpt-4o-mini"],
    "trend_analysis":       ["antigravity/antigravity-gemini-3-pro-high", "gemini/gemini-2.5-flash", "github_copilot/gpt-4o", "gemini/gemini-2.0-flash"],
    "clip_selection":       ["antigravity/antigravity-gemini-3-flash", "codex/codex-mini-latest", "github_copilot/gpt-4o", "gemini/gemini-2.0-flash"],
    "decision_making":      ["antigravity/antigravity-claude-sonnet-4-6", "codex/gpt-5.2-codex", "github_copilot/gpt-4o", "gemini/gemini-2.5-pro", "claude-sonnet-4-20250514"],
    "hashtag_generation":   ["antigravity/antigravity-gemini-3-flash", "gemini/gemini-2.0-flash", "github_copilot/gpt-4o"],
    "content_planning":     ["antigravity/antigravity-claude-sonnet-4-6", "codex/gpt-5.2-codex", "github_copilot/gpt-4o", "gemini/gemini-2.5-flash"],
    "video_prompt":         ["antigravity/antigravity-gemini-3-flash", "codex/gpt-5.2-codex", "github_copilot/gpt-4o", "gemini/gemini-2.5-flash"],
    "general":              ["antigravity/antigravity-gemini-3-flash", "codex/codex-mini-latest", "gemini/gemini-2.0-flash", "github_copilot/gpt-4o", "gpt-4o-mini"],
}

# Default system prompts per task type
SYSTEM_PROMPTS: dict[str, str] = {
    "script_writing": (
        "You are an expert short-form video scriptwriter. "
        "Write engaging scripts optimized for TikTok/YouTube Shorts/Reels. "
        "Keep it punchy, hook-first, and under the target duration."
    ),
    "caption_generation": (
        "You are a social media caption expert. "
        "Write captions that drive engagement, include relevant hashtags, "
        "and use a tone appropriate for the niche."
    ),
    "trend_analysis": (
        "You are a trend analysis expert for short-form video platforms. "
        "Analyze trends, identify emerging topics, and provide actionable insights."
    ),
    "clip_selection": (
        "You are a clip selection assistant. Analyze video content "
        "and identify the most engaging segments for short-form clips."
    ),
    "decision_making": (
        "You are an AI content strategy assistant. "
        "Make decisions about content creation, scheduling, and resource allocation."
    ),
    "hashtag_generation": (
        "You are a hashtag optimization expert. "
        "Generate relevant, trending hashtags to maximize discoverability."
    ),
    "video_prompt": (
        "You are an expert at writing prompts for AI video generation models. "
        "Create detailed, visual prompts that produce high-quality short-form video clips."
    ),
    "general": "You are a helpful AI assistant for the Arka content automation platform.",
}


@dataclass
class BrainResponse:
    """Response from the Brain."""
    content: str
    model: str
    task_type: str
    usage: dict[str, int] = field(default_factory=dict)   # tokens
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolDefinition:
    """A tool the LLM can call."""
    name: str
    description: str
    parameters: dict[str, Any]  # JSON schema


class Brain:
    """Task-aware LLM routing with litellm.

    Usage::

        brain = Brain()
        response = await brain.complete("Write a gaming clip script", "script_writing")
        response = await brain.complete_with_tools(prompt, tools, "decision_making")
    """

    def __init__(
        self,
        model_routing: dict[str, list[str]] | None = None,
        system_prompts: dict[str, str] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 2048,
    ) -> None:
        self._routing = model_routing or DEFAULT_MODEL_ROUTING
        self._system_prompts = system_prompts or SYSTEM_PROMPTS
        self._temperature = temperature
        self._max_tokens = max_tokens

    # -- model selection -----------------------------------------------------

    def get_model_for_task(self, task_type: str) -> str:
        """Select the best model for a given task type.

        Returns the first (preferred) model from the routing table.
        Falls back to 'general' if task_type unknown.
        """
        models = self._routing.get(task_type) or self._routing.get("general", [])
        if not models:
            return "gpt-4o-mini"
        return models[0]

    def get_models_for_task(self, task_type: str) -> list[str]:
        """Get all candidate models for a task type (ordered by preference)."""
        return list(self._routing.get(task_type) or self._routing.get("general", []))

    def get_system_prompt(self, task_type: str) -> str:
        """Get the system prompt for a task type."""
        return self._system_prompts.get(
            task_type,
            self._system_prompts.get("general", ""),
        )

    def get_context_limit(self, task_type: str = "general") -> int:
        """Return the *input* token budget for a task's preferred model.

        This is ``context_window − max_output`` — the number of input
        tokens we can send without risking overflow.  It is the value
        that :class:`ContextWindowManager` should use as ``max_tokens``.
        """
        model = self.get_model_for_task(task_type)
        spec = get_model_context_spec(model)
        return spec.context_window - spec.max_output

    # -- completion ----------------------------------------------------------

    async def complete(
        self,
        prompt: str,
        task_type: str = "general",
        *,
        context: str | None = None,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> BrainResponse:
        """Send a prompt to the LLM and return the response.

        Automatically falls back to the next model in the routing table
        if the preferred model fails (e.g. rate limit, auth error).

        Parameters
        ----------
        prompt : str
        task_type : str
        context : str, optional
            Additional context injected into the system prompt.
        model : str, optional
            Override model selection (disables fallback).
        temperature : float, optional
        max_tokens : int, optional

        Returns
        -------
        BrainResponse
        """
        system = self.get_system_prompt(task_type)
        if context:
            system += f"\n\n--- Context ---\n{context}"

        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ]

        kwargs = {
            "messages": messages,
            "temperature": temperature or self._temperature,
            "max_tokens": max_tokens or self._max_tokens,
        }

        # If a specific model is requested, call it directly (no fallback)
        if model:
            trimmed_msgs, capped_out = self._enforce_model_limits(
                model, messages, kwargs["max_tokens"],
            )
            kwargs["messages"] = trimmed_msgs
            kwargs["max_tokens"] = capped_out
            response = await self._call_litellm(model=model, **kwargs)
            return self._parse_response(response, model, task_type)

        # Otherwise try each candidate model in order
        return await self._complete_with_fallback(task_type, **kwargs)

    async def _complete_with_fallback(
        self,
        task_type: str,
        **kwargs: Any,
    ) -> BrainResponse:
        """Try each model in the routing table until one succeeds.

        Before each attempt the messages and max_tokens are trimmed to
        fit within the model's context window so we never send a
        payload the model will reject.
        """
        candidates = self.get_models_for_task(task_type)
        if not candidates:
            candidates = ["gemini/gemini-2.0-flash"]

        original_messages = kwargs.pop("messages")
        original_max_tokens = kwargs.pop("max_tokens", self._max_tokens)
        original_tools = kwargs.get("tools")

        last_error: Exception | None = None
        for model_name in candidates:
            try:
                trimmed_msgs, capped_out = self._enforce_model_limits(
                    model_name, original_messages, original_max_tokens,
                    tools=original_tools,
                )
                response = await self._call_litellm(
                    model=model_name,
                    messages=trimmed_msgs,
                    max_tokens=capped_out,
                    **kwargs,
                )
                return self._parse_response(response, model_name, task_type)
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                # Provide a clearer log for quota-based auto-switch
                if _is_quota_exhausted(exc):
                    logger.info(
                        "Antigravity quota protection: %s auto-switched "
                        "(remaining ≤ threshold) for task %s — trying next",
                        model_name,
                        task_type,
                    )
                else:
                    logger.warning(
                        "Model %s failed for task %s: %s — trying next",
                        model_name,
                        task_type,
                        exc,
                    )

        # All models failed
        logger.error("All models failed for task %s", task_type)
        raise last_error  # type: ignore[misc]

    async def complete_with_tools(
        self,
        prompt: str,
        tools: list[ToolDefinition],
        task_type: str = "decision_making",
        *,
        context: str | None = None,
        model: str | None = None,
    ) -> BrainResponse:
        """Send a prompt with tool definitions for function calling.

        Automatically falls back to the next model in the routing table
        if the preferred model fails.

        Parameters
        ----------
        prompt : str
        tools : list[ToolDefinition]
        task_type : str
        context : str, optional
        model : str, optional
            Override model selection (disables fallback).

        Returns
        -------
        BrainResponse
        """
        system = self.get_system_prompt(task_type)
        if context:
            system += f"\n\n--- Context ---\n{context}"

        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ]

        tool_defs = [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                },
            }
            for t in tools
        ]

        kwargs = {
            "messages": messages,
            "temperature": self._temperature,
            "max_tokens": self._max_tokens,
            "tools": tool_defs,
        }

        if model:
            trimmed_msgs, capped_out = self._enforce_model_limits(
                model, messages, self._max_tokens, tools=tool_defs,
            )
            kwargs["messages"] = trimmed_msgs
            kwargs["max_tokens"] = capped_out
            response = await self._call_litellm(model=model, **kwargs)
            return self._parse_response(response, model, task_type)

        return await self._complete_with_fallback(task_type, **kwargs)

    async def complete_multi_turn(
        self,
        messages: list[dict[str, str]],
        task_type: str = "general",
        *,
        model: str | None = None,
    ) -> BrainResponse:
        """Continue a multi-turn conversation.

        Automatically falls back to the next model in the routing table
        if the preferred model fails.

        Parameters
        ----------
        messages : list[dict]
            Full message history (system + user + assistant turns).
        task_type : str
        model : str, optional
            Override model selection (disables fallback).

        Returns
        -------
        BrainResponse
        """
        kwargs = {
            "messages": messages,
            "temperature": self._temperature,
            "max_tokens": self._max_tokens,
        }

        if model:
            trimmed_msgs, capped_out = self._enforce_model_limits(
                model, messages, self._max_tokens,
            )
            kwargs["messages"] = trimmed_msgs
            kwargs["max_tokens"] = capped_out
            response = await self._call_litellm(model=model, **kwargs)
            return self._parse_response(response, model, task_type)

        return await self._complete_with_fallback(task_type, **kwargs)

    # -- internal ------------------------------------------------------------

    @staticmethod
    def _trim_messages_to_fit(
        messages: list[dict[str, str]],
        max_input_tokens: int,
        reserved_for_output: int = 2048,
    ) -> list[dict[str, str]]:
        """Trim *messages* so their estimated tokens fit within *max_input_tokens*.

        Strategy:
          1. System message (messages[0]) is ALWAYS kept — it is trimmed
             only as an absolute last resort.
          2. The last user message is kept intact.
          3. Middle messages (conversation history / context) are dropped
             oldest-first until we fit.
          4. If still over, the ``--- Context ---`` block in the system
             message is truncated.

        Returns a new list; the original is never mutated.
        """
        budget = max_input_tokens - reserved_for_output

        def _total_tokens(msgs: list[dict[str, str]]) -> int:
            return sum(estimate_tokens(m.get("content", "")) for m in msgs)

        # Fast path — already fits
        if _total_tokens(messages) <= budget:
            return messages

        # Separate system, user/assistant history, last user message
        result = list(messages)

        # Keep dropping middle messages until it fits
        while len(result) > 2 and _total_tokens(result) > budget:
            # Drop the second message (oldest after system)
            result.pop(1)

        if _total_tokens(result) <= budget:
            return result

        # Still over budget — trim the context block inside system message
        if result and result[0].get("role") == "system":
            sys_content = result[0]["content"]
            ctx_marker = "\n\n--- Context ---\n"
            if ctx_marker in sys_content:
                base, ctx = sys_content.split(ctx_marker, 1)
                # Calculate how much room is left after base + last message
                base_tokens = estimate_tokens(base)
                last_tokens = sum(
                    estimate_tokens(m.get("content", ""))
                    for m in result[1:]
                )
                remaining = budget - base_tokens - last_tokens
                if remaining > 100:
                    # Keep only what fits (chars ≈ tokens × 4)
                    trimmed_ctx = ctx[: remaining * 4]
                    result[0] = {
                        "role": "system",
                        "content": f"{base}{ctx_marker}{trimmed_ctx}\n[...context trimmed to fit model limit]",
                    }
                else:
                    # Drop context entirely
                    result[0] = {"role": "system", "content": base}

        return result

    @staticmethod
    def _enforce_model_limits(
        model: str,
        messages: list[dict[str, str]],
        max_tokens: int,
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[list[dict[str, str]], int]:
        """Enforce the model's context limit on *messages* and *max_tokens*.

        Returns ``(trimmed_messages, capped_max_tokens)``.
        """
        spec = get_model_context_spec(model)

        # Cap max_tokens (output) to the model's limit
        capped_output = min(max_tokens, spec.max_output)

        # Estimate tool definition overhead (tools consume input tokens)
        tool_overhead = 0
        if tools:
            import json as _json
            tool_overhead = estimate_tokens(_json.dumps(tools))

        # Available input budget = context_window − output − tool overhead
        input_budget = spec.context_window - capped_output - tool_overhead

        trimmed = Brain._trim_messages_to_fit(
            messages,
            max_input_tokens=input_budget + capped_output,  # total budget for trim fn
            reserved_for_output=capped_output,
        )

        return trimmed, capped_output

    @staticmethod
    async def _call_litellm(
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2048,
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Call litellm.acompletion or a custom OAuth provider.

        Models prefixed with ``antigravity/`` or ``codex/`` are routed to
        the corresponding OAuth provider in :mod:`core.agent.oauth_providers`.
        All other models go through LiteLLM as before.
        """
        # --- Custom OAuth providers ---
        if model.startswith(ANTIGRAVITY_PREFIX):
            from core.agent.oauth_providers import antigravity_completion

            ag_model = model[len(ANTIGRAVITY_PREFIX):]
            return await antigravity_completion(
                ag_model,
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                tools=tools,
            )

        if model.startswith(CODEX_PREFIX):
            from core.agent.oauth_providers import codex_completion

            codex_model = model[len(CODEX_PREFIX):]
            return await codex_completion(
                codex_model,
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                tools=tools,
            )

        # --- Standard LiteLLM ---
        import litellm

        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            kwargs["tools"] = tools

        response = await litellm.acompletion(**kwargs)
        return response  # type: ignore[return-value]

    @staticmethod
    def _parse_response(
        response: Any, model: str, task_type: str
    ) -> BrainResponse:
        """Parse a litellm response into BrainResponse.

        Handles both LiteLLM ModelResponse objects and plain dicts
        returned by custom OAuth providers (Antigravity, Codex).
        """
        try:
            # --- dict response from OAuth providers ---
            if isinstance(response, dict):
                choices = response.get("choices", [])
                if not choices:
                    return BrainResponse(
                        content=str(response), model=model, task_type=task_type
                    )
                message = choices[0].get("message", {})
                content = message.get("content", "")
                tool_calls_raw = message.get("tool_calls") or []
                tool_calls = []
                for tc in tool_calls_raw:
                    if isinstance(tc, dict):
                        func = tc.get("function", {})
                        tool_calls.append({
                            "id": tc.get("id", ""),
                            "name": func.get("name", ""),
                            "arguments": func.get("arguments", ""),
                        })
                usage_raw = response.get("usage", {})
                usage = {
                    "prompt_tokens": usage_raw.get("prompt_tokens", 0),
                    "completion_tokens": usage_raw.get("completion_tokens", 0),
                    "total_tokens": usage_raw.get("total_tokens", 0),
                }
                return BrainResponse(
                    content=content,
                    model=model,
                    task_type=task_type,
                    usage=usage,
                    tool_calls=tool_calls,
                    raw=response,
                )

            # --- LiteLLM ModelResponse object ---
            choice = response.choices[0]
            message = choice.message

            content = message.content or ""
            tool_calls = []
            if hasattr(message, "tool_calls") and message.tool_calls:
                for tc in message.tool_calls:
                    tool_calls.append({
                        "id": tc.id,
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    })

            usage = {}
            if hasattr(response, "usage") and response.usage:
                usage = {
                    "prompt_tokens": response.usage.prompt_tokens,
                    "completion_tokens": response.usage.completion_tokens,
                    "total_tokens": response.usage.total_tokens,
                }

            return BrainResponse(
                content=content,
                model=model,
                task_type=task_type,
                usage=usage,
                tool_calls=tool_calls,
                raw=response.model_dump() if hasattr(response, "model_dump") else {},
            )
        except (AttributeError, IndexError, KeyError) as e:
            logger.error("Failed to parse LLM response: %s", e)
            return BrainResponse(
                content=str(response),
                model=model,
                task_type=task_type,
            )
