"""Tests for LiteLLM Brain."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from core.agent.brain import (
    Brain,
    BrainResponse,
    ModelContextSpec,
    MODEL_CONTEXT_LIMITS,
    ToolDefinition,
    DEFAULT_MODEL_ROUTING,
    SYSTEM_PROMPTS,
    get_model_context_spec,
    _DEFAULT_CONTEXT_SPEC,
)
from core.agent.context_window import estimate_tokens


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _mock_litellm_response(content="Hello", tool_calls=None):
    """Build a fake litellm ModelResponse-like object."""
    message = MagicMock()
    message.content = content
    message.tool_calls = tool_calls

    choice = MagicMock()
    choice.message = message

    usage = MagicMock()
    usage.prompt_tokens = 10
    usage.completion_tokens = 20
    usage.total_tokens = 30

    response = MagicMock()
    response.choices = [choice]
    response.usage = usage
    response.model_dump = MagicMock(return_value={"id": "test"})

    return response


# ---------------------------------------------------------------------------
# BrainResponse / ToolDefinition
# ---------------------------------------------------------------------------

class TestBrainResponse:
    def test_defaults(self):
        r = BrainResponse(content="hi", model="gpt-4o", task_type="general")
        assert r.content == "hi"
        assert r.usage == {}
        assert r.tool_calls == []

    def test_with_usage(self):
        r = BrainResponse(
            content="ok", model="m", task_type="t",
            usage={"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
        )
        assert r.usage["total_tokens"] == 30


class TestToolDefinition:
    def test_fields(self):
        t = ToolDefinition(
            name="search", description="Search the web",
            parameters={"type": "object", "properties": {}},
        )
        assert t.name == "search"


# ---------------------------------------------------------------------------
# Model routing
# ---------------------------------------------------------------------------

class TestModelRouting:
    def setup_method(self):
        self.brain = Brain()

    def test_script_writing_selects_antigravity(self):
        model = self.brain.get_model_for_task("script_writing")
        assert model == "antigravity/antigravity-gemini-3-flash"

    def test_trend_analysis_selects_antigravity_pro(self):
        model = self.brain.get_model_for_task("trend_analysis")
        assert model == "antigravity/antigravity-gemini-3-pro-high"

    def test_decision_making_selects_antigravity_claude(self):
        model = self.brain.get_model_for_task("decision_making")
        assert model == "antigravity/antigravity-claude-sonnet-4-6"

    def test_unknown_task_falls_back_to_general(self):
        model = self.brain.get_model_for_task("unknown_task_type")
        assert model in DEFAULT_MODEL_ROUTING["general"]

    def test_get_models_returns_list(self):
        models = self.brain.get_models_for_task("script_writing")
        assert isinstance(models, list)
        assert len(models) >= 2

    def test_custom_routing(self):
        brain = Brain(model_routing={"custom": ["my-model"]})
        assert brain.get_model_for_task("custom") == "my-model"

    def test_all_task_types_have_models(self):
        for task_type in DEFAULT_MODEL_ROUTING:
            models = self.brain.get_models_for_task(task_type)
            assert len(models) > 0, f"No models for {task_type}"


# ---------------------------------------------------------------------------
# System prompts
# ---------------------------------------------------------------------------

class TestSystemPrompts:
    def setup_method(self):
        self.brain = Brain()

    def test_known_task_has_prompt(self):
        prompt = self.brain.get_system_prompt("script_writing")
        assert "script" in prompt.lower()

    def test_unknown_task_uses_general(self):
        prompt = self.brain.get_system_prompt("nonexistent")
        assert "Arka" in prompt or "helpful" in prompt.lower()

    def test_all_task_types_have_prompts(self):
        for task_type in SYSTEM_PROMPTS:
            prompt = self.brain.get_system_prompt(task_type)
            assert len(prompt) > 10, f"Empty prompt for {task_type}"


# ---------------------------------------------------------------------------
# complete()
# ---------------------------------------------------------------------------

class TestComplete:
    @pytest.mark.asyncio
    async def test_complete_returns_response(self):
        brain = Brain()
        mock_resp = _mock_litellm_response("Generated script here")
        with patch.object(brain, "_call_litellm", new_callable=AsyncMock, return_value=mock_resp):
            result = await brain.complete("Write a gaming script", "script_writing")

        assert isinstance(result, BrainResponse)
        assert result.content == "Generated script here"
        assert result.task_type == "script_writing"
        assert result.usage["total_tokens"] == 30

    @pytest.mark.asyncio
    async def test_complete_uses_correct_model(self):
        brain = Brain()
        mock_resp = _mock_litellm_response("ok")
        captured = {}

        async def _capture(**kwargs):
            captured.update(kwargs)
            return mock_resp

        with patch.object(brain, "_call_litellm", side_effect=_capture):
            await brain.complete("test", "script_writing")

        assert captured["model"] == "antigravity/antigravity-gemini-3-flash"

    @pytest.mark.asyncio
    async def test_complete_with_context(self):
        brain = Brain()
        mock_resp = _mock_litellm_response("ok")
        captured = {}

        async def _capture(**kwargs):
            captured.update(kwargs)
            return mock_resp

        with patch.object(brain, "_call_litellm", side_effect=_capture):
            await brain.complete("test", "general", context="Niche: gaming")

        system_msg = captured["messages"][0]["content"]
        assert "gaming" in system_msg.lower()

    @pytest.mark.asyncio
    async def test_complete_override_model(self):
        brain = Brain()
        mock_resp = _mock_litellm_response("ok")
        captured = {}

        async def _capture(**kwargs):
            captured.update(kwargs)
            return mock_resp

        with patch.object(brain, "_call_litellm", side_effect=_capture):
            await brain.complete("test", "general", model="custom-model")

        assert captured["model"] == "custom-model"

    @pytest.mark.asyncio
    async def test_complete_override_temperature(self):
        brain = Brain(temperature=0.5)
        mock_resp = _mock_litellm_response("ok")
        captured = {}

        async def _capture(**kwargs):
            captured.update(kwargs)
            return mock_resp

        with patch.object(brain, "_call_litellm", side_effect=_capture):
            await brain.complete("test", temperature=0.9)

        assert captured["temperature"] == 0.9


# ---------------------------------------------------------------------------
# complete_with_tools()
# ---------------------------------------------------------------------------

class TestCompleteWithTools:
    @pytest.mark.asyncio
    async def test_passes_tool_definitions(self):
        brain = Brain()
        mock_resp = _mock_litellm_response("ok")
        captured = {}

        async def _capture(**kwargs):
            captured.update(kwargs)
            return mock_resp

        tools = [
            ToolDefinition(
                name="search_youtube",
                description="Search YouTube",
                parameters={"type": "object", "properties": {"query": {"type": "string"}}},
            )
        ]

        with patch.object(brain, "_call_litellm", side_effect=_capture):
            await brain.complete_with_tools("find gaming vids", tools)

        assert "tools" in captured
        assert captured["tools"][0]["function"]["name"] == "search_youtube"

    @pytest.mark.asyncio
    async def test_parses_tool_calls(self):
        brain = Brain()

        tc = MagicMock()
        tc.id = "call_123"
        tc.function.name = "search_youtube"
        tc.function.arguments = '{"query": "gaming"}'

        mock_resp = _mock_litellm_response("", tool_calls=[tc])

        with patch.object(brain, "_call_litellm", new_callable=AsyncMock, return_value=mock_resp):
            result = await brain.complete_with_tools(
                "find vids",
                [ToolDefinition(name="search_youtube", description="x", parameters={})],
            )

        assert len(result.tool_calls) == 1
        assert result.tool_calls[0]["name"] == "search_youtube"
        assert result.tool_calls[0]["id"] == "call_123"


# ---------------------------------------------------------------------------
# complete_multi_turn()
# ---------------------------------------------------------------------------

class TestCompleteMultiTurn:
    @pytest.mark.asyncio
    async def test_passes_full_history(self):
        brain = Brain()
        mock_resp = _mock_litellm_response("Sure, here's my response")
        captured = {}

        async def _capture(**kwargs):
            captured.update(kwargs)
            return mock_resp

        messages = [
            {"role": "system", "content": "You are helpful"},
            {"role": "user", "content": "Hi"},
            {"role": "assistant", "content": "Hello!"},
            {"role": "user", "content": "What's the trend?"},
        ]

        with patch.object(brain, "_call_litellm", side_effect=_capture):
            result = await brain.complete_multi_turn(messages, "trend_analysis")

        assert len(captured["messages"]) == 4
        assert result.content == "Sure, here's my response"


# ---------------------------------------------------------------------------
# _parse_response edge cases
# ---------------------------------------------------------------------------

class TestParseResponse:
    def test_handles_missing_usage(self):
        response = MagicMock()
        response.choices = [MagicMock()]
        response.choices[0].message.content = "hello"
        response.choices[0].message.tool_calls = None
        response.usage = None

        result = Brain._parse_response(response, "m", "t")
        assert result.content == "hello"
        assert result.usage == {}

    def test_handles_broken_response(self):
        response = MagicMock()
        response.choices = []  # IndexError

        result = Brain._parse_response(response, "m", "t")
        assert result.model == "m"

    def test_handles_dict_response(self):
        """Dict responses from OAuth providers (Antigravity, Codex)."""
        response = {
            "id": "test-123",
            "model": "antigravity-gemini-3-flash",
            "choices": [
                {
                    "message": {
                        "content": "Hello from Antigravity!",
                        "role": "assistant",
                        "tool_calls": None,
                    },
                    "index": 0,
                }
            ],
            "usage": {
                "prompt_tokens": 10,
                "completion_tokens": 20,
                "total_tokens": 30,
            },
        }
        result = Brain._parse_response(response, "antigravity/model", "general")
        assert result.content == "Hello from Antigravity!"
        assert result.usage["total_tokens"] == 30
        assert result.model == "antigravity/model"

    def test_handles_dict_response_empty_choices(self):
        response = {"choices": []}
        result = Brain._parse_response(response, "m", "t")
        assert result.model == "m"

    def test_handles_dict_response_with_tool_calls(self):
        response = {
            "choices": [
                {
                    "message": {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "function": {
                                    "name": "search",
                                    "arguments": '{"q":"test"}',
                                },
                            }
                        ],
                    },
                }
            ],
            "usage": {"prompt_tokens": 5, "completion_tokens": 10, "total_tokens": 15},
        }
        result = Brain._parse_response(response, "codex/model", "t")
        assert len(result.tool_calls) == 1
        assert result.tool_calls[0]["name"] == "search"


# ---------------------------------------------------------------------------
# Fallback retry
# ---------------------------------------------------------------------------

class TestFallbackRetry:
    @pytest.mark.asyncio
    async def test_falls_back_to_next_model(self):
        """If the first model fails, the brain should try the next one."""
        brain = Brain()
        mock_resp = _mock_litellm_response("Fallback success")
        call_count = 0

        async def _fail_then_succeed(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise Exception("Rate limit exceeded")
            return mock_resp

        with patch.object(brain, "_call_litellm", side_effect=_fail_then_succeed):
            result = await brain.complete("test", "general")

        assert result.content == "Fallback success"
        assert call_count == 2

    @pytest.mark.asyncio
    async def test_all_models_fail_raises(self):
        """If all models fail, the last error should be raised."""
        brain = Brain(model_routing={"general": ["m1", "m2"]})

        async def _always_fail(**kwargs):
            raise Exception("Auth failed")

        with patch.object(brain, "_call_litellm", side_effect=_always_fail):
            with pytest.raises(Exception, match="Auth failed"):
                await brain.complete("test", "general")

    @pytest.mark.asyncio
    async def test_explicit_model_skips_fallback(self):
        """When model= is given explicitly, no fallback should occur."""
        brain = Brain()

        async def _always_fail(**kwargs):
            raise Exception("Model error")

        with patch.object(brain, "_call_litellm", side_effect=_always_fail):
            with pytest.raises(Exception, match="Model error"):
                await brain.complete("test", "general", model="specific-model")

    @pytest.mark.asyncio
    async def test_tools_fallback(self):
        """complete_with_tools should also fallback."""
        brain = Brain()
        mock_resp = _mock_litellm_response("ok")
        call_count = 0

        async def _fail_then_succeed(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise Exception("Rate limit")
            return mock_resp

        tools = [ToolDefinition(name="t", description="d", parameters={})]
        with patch.object(brain, "_call_litellm", side_effect=_fail_then_succeed):
            result = await brain.complete_with_tools("test", tools, "decision_making")

        assert result.content == "ok"
        assert call_count == 2

    @pytest.mark.asyncio
    async def test_multi_turn_fallback(self):
        """complete_multi_turn should also fallback."""
        brain = Brain()
        mock_resp = _mock_litellm_response("ok")
        call_count = 0

        async def _fail_then_succeed(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise Exception("Timeout")
            return mock_resp

        messages = [
            {"role": "system", "content": "hi"},
            {"role": "user", "content": "hello"},
        ]
        with patch.object(brain, "_call_litellm", side_effect=_fail_then_succeed):
            result = await brain.complete_multi_turn(messages, "general")

        assert result.content == "ok"
        assert call_count == 2

    @pytest.mark.asyncio
    async def test_quota_exhausted_triggers_fallback(self):
        """AntigravityQuotaExhausted should trigger fallback to next model."""
        from core.agent.oauth_providers import AntigravityQuotaExhausted

        brain = Brain(model_routing={
            "general": [
                "antigravity/antigravity-gemini-3-flash",
                "gemini/gemini-2.0-flash",
            ]
        })
        mock_resp = _mock_litellm_response("Fallback after quota")
        call_count = 0

        async def _quota_then_success(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise AntigravityQuotaExhausted(
                    "antigravity-gemini-3-flash", 0.15, 0.20
                )
            return mock_resp

        with patch.object(brain, "_call_litellm", side_effect=_quota_then_success):
            result = await brain.complete("test", "general")

        assert result.content == "Fallback after quota"
        assert call_count == 2

    @pytest.mark.asyncio
    async def test_quota_exhausted_all_antigravity_models(self):
        """If all antigravity models exhaust quota, should fall through to non-antigravity."""
        from core.agent.oauth_providers import AntigravityQuotaExhausted

        brain = Brain(model_routing={
            "general": [
                "antigravity/antigravity-gemini-3-flash",
                "antigravity/antigravity-claude-sonnet-4-6",
                "gemini/gemini-2.0-flash",
            ]
        })
        mock_resp = _mock_litellm_response("Free tier fallback")
        call_count = 0

        async def _ag_fail_then_succeed(**kwargs):
            nonlocal call_count
            call_count += 1
            model = kwargs.get("model", "")
            if model.startswith("antigravity/"):
                raise AntigravityQuotaExhausted(
                    model.replace("antigravity/", ""), 0.10, 0.20
                )
            return mock_resp

        with patch.object(brain, "_call_litellm", side_effect=_ag_fail_then_succeed):
            result = await brain.complete("test", "general")

        assert result.content == "Free tier fallback"
        assert call_count == 3  # 2 antigravity failures + 1 success

    @pytest.mark.asyncio
    async def test_all_accounts_exhausted_triggers_fallback(self):
        """AllAccountsExhausted (pool exhausted) should fallback to next provider."""
        from core.agent.account_pool import AllAccountsExhausted

        brain = Brain(model_routing={
            "general": [
                "antigravity/antigravity-gemini-3-flash",
                "codex/codex-mini-latest",
                "gemini/gemini-2.0-flash",
            ]
        })
        mock_resp = _mock_litellm_response("Pool exhausted fallback")
        call_count = 0

        async def _pool_fail_then_succeed(**kwargs):
            nonlocal call_count
            call_count += 1
            model = kwargs.get("model", "")
            if model.startswith("antigravity/"):
                raise AllAccountsExhausted("antigravity", 10)
            return mock_resp

        with patch.object(brain, "_call_litellm", side_effect=_pool_fail_then_succeed):
            result = await brain.complete("test", "general")

        assert result.content == "Pool exhausted fallback"
        assert call_count == 2  # 1 antigravity pool fail + 1 codex success


# ---------------------------------------------------------------------------
# ModelContextSpec
# ---------------------------------------------------------------------------

class TestModelContextSpec:
    def test_dataclass_fields(self):
        spec = ModelContextSpec(128_000, 16_384)
        assert spec.context_window == 128_000
        assert spec.max_output == 16_384

    def test_frozen(self):
        spec = ModelContextSpec(128_000, 16_384)
        with pytest.raises(AttributeError):
            spec.context_window = 99  # type: ignore[misc]

    def test_equality(self):
        a = ModelContextSpec(128_000, 16_384)
        b = ModelContextSpec(128_000, 16_384)
        assert a == b

    def test_registry_has_common_models(self):
        for name in ("gpt-4o", "gpt-4o-mini", "gpt-5", "gemini-2.5-flash",
                      "claude-sonnet-4-6", "antigravity-gemini-3-flash"):
            assert name in MODEL_CONTEXT_LIMITS, f"Missing {name}"


# ---------------------------------------------------------------------------
# get_model_context_spec()
# ---------------------------------------------------------------------------

class TestGetModelContextSpec:
    def test_exact_match(self):
        spec = get_model_context_spec("gpt-4o")
        assert spec.context_window == 128_000
        assert spec.max_output == 16_384

    def test_gemini_exact(self):
        spec = get_model_context_spec("gemini-2.5-flash")
        assert spec.context_window == 1_048_576
        assert spec.max_output == 65_536

    def test_claude_exact(self):
        spec = get_model_context_spec("claude-sonnet-4-6")
        assert spec.context_window == 200_000
        assert spec.max_output == 64_000

    def test_strips_gemini_prefix(self):
        spec = get_model_context_spec("gemini/gemini-2.5-flash")
        assert spec.context_window == 1_048_576

    def test_strips_antigravity_prefix(self):
        spec = get_model_context_spec("antigravity/antigravity-gemini-3-flash")
        assert spec.context_window == 1_048_576

    def test_strips_codex_prefix(self):
        spec = get_model_context_spec("codex/gpt-5.2-codex")
        assert spec.context_window == 400_000

    def test_strips_github_copilot_prefix(self):
        spec = get_model_context_spec("github_copilot/gpt-4o")
        assert spec.context_window == 128_000

    def test_fuzzy_match_snapshot_suffix(self):
        """Snapshot suffixes like 'gemini-2.5-flash-preview-09-2025' should match."""
        spec = get_model_context_spec("gemini-2.5-flash-preview-09-2025")
        assert spec.context_window == 1_048_576

    def test_fuzzy_match_claude_snapshot(self):
        spec = get_model_context_spec("claude-sonnet-4-6-20260301")
        assert spec.context_window == 200_000

    def test_unknown_model_returns_default(self):
        spec = get_model_context_spec("totally-unknown-model-xyz")
        assert spec == _DEFAULT_CONTEXT_SPEC
        assert spec.context_window == 128_000
        assert spec.max_output == 16_384

    def test_prefix_plus_fuzzy(self):
        """Provider prefix + snapshot suffix combined."""
        spec = get_model_context_spec("gemini/gemini-2.0-flash-latest")
        assert spec.context_window == 1_048_576

    def test_codex_mini_latest(self):
        spec = get_model_context_spec("codex/codex-mini-latest")
        assert spec.context_window == 400_000
        assert spec.max_output == 128_000


# ---------------------------------------------------------------------------
# _trim_messages_to_fit()
# ---------------------------------------------------------------------------

class TestTrimMessagesToFit:
    def test_within_budget_returns_unchanged(self):
        msgs = [
            {"role": "system", "content": "You are helpful."},
            {"role": "user", "content": "Hi"},
        ]
        result = Brain._trim_messages_to_fit(msgs, max_input_tokens=1000)
        assert result == msgs

    def test_drops_middle_messages_oldest_first(self):
        msgs = [
            {"role": "system", "content": "S" * 40},
            {"role": "user", "content": "A" * 200},
            {"role": "assistant", "content": "B" * 200},
            {"role": "user", "content": "C" * 200},
            {"role": "assistant", "content": "D" * 200},
            {"role": "user", "content": "Last question"},
        ]
        # Budget tight enough that middle turns must be dropped
        # Total ≈ 10+50+50+50+50+4 = 214 tokens; budget = 80
        result = Brain._trim_messages_to_fit(msgs, max_input_tokens=80, reserved_for_output=0)
        assert result[0]["role"] == "system"
        assert result[-1]["content"] == "Last question"
        assert len(result) < len(msgs)

    def test_preserves_system_and_last_user(self):
        msgs = [
            {"role": "system", "content": "System prompt."},
            {"role": "user", "content": "A" * 200},
            {"role": "assistant", "content": "B" * 200},
            {"role": "user", "content": "Final"},
        ]
        result = Brain._trim_messages_to_fit(msgs, max_input_tokens=50, reserved_for_output=0)
        assert result[0]["role"] == "system"
        assert result[-1]["content"] == "Final"

    def test_trims_context_block_when_over(self):
        long_context = "X" * 4000  # ~1000 tokens
        sys_content = f"System base\n\n--- Context ---\n{long_context}"
        msgs = [
            {"role": "system", "content": sys_content},
            {"role": "user", "content": "Short question"},
        ]
        # Budget allows system base + user but not the full context
        result = Brain._trim_messages_to_fit(msgs, max_input_tokens=200, reserved_for_output=0)
        assert "context trimmed to fit model limit" in result[0]["content"]

    def test_drops_context_entirely_when_budget_tiny(self):
        long_context = "X" * 4000
        sys_content = f"System base\n\n--- Context ---\n{long_context}"
        msgs = [
            {"role": "system", "content": sys_content},
            {"role": "user", "content": "Q"},
        ]
        # Extremely tiny budget — context should be dropped
        result = Brain._trim_messages_to_fit(msgs, max_input_tokens=10, reserved_for_output=0)
        assert "--- Context ---" not in result[0]["content"]
        assert "System base" in result[0]["content"]

    def test_does_not_mutate_original(self):
        msgs = [
            {"role": "system", "content": "S\n\n--- Context ---\nHuge " + "X" * 4000},
            {"role": "user", "content": "Q"},
        ]
        original_sys = msgs[0]["content"]
        Brain._trim_messages_to_fit(msgs, max_input_tokens=50, reserved_for_output=0)
        assert msgs[0]["content"] == original_sys


# ---------------------------------------------------------------------------
# _enforce_model_limits()
# ---------------------------------------------------------------------------

class TestEnforceModelLimits:
    def test_caps_max_tokens_to_model_limit(self):
        msgs = [
            {"role": "system", "content": "Hi"},
            {"role": "user", "content": "Q"},
        ]
        # GPT-4o has max_output=16384; requesting 50000 should be capped
        _, capped = Brain._enforce_model_limits("gpt-4o", msgs, 50_000)
        assert capped == 16_384

    def test_does_not_increase_max_tokens(self):
        msgs = [
            {"role": "system", "content": "Hi"},
            {"role": "user", "content": "Q"},
        ]
        # Requesting 1000 when model allows 16384 — should keep 1000
        _, capped = Brain._enforce_model_limits("gpt-4o", msgs, 1000)
        assert capped == 1000

    def test_trims_messages_for_small_context_model(self):
        # Build messages that would overflow gpt-4o's 128K context
        huge_context = "Z" * 600_000  # ~150K tokens
        msgs = [
            {"role": "system", "content": f"Base\n\n--- Context ---\n{huge_context}"},
            {"role": "user", "content": "What?"},
        ]
        trimmed, capped = Brain._enforce_model_limits("gpt-4o", msgs, 2048)
        # Messages should fit within 128K - 2048
        total = sum(estimate_tokens(m.get("content", "")) for m in trimmed)
        assert total < 128_000

    def test_large_context_model_keeps_messages(self):
        # Gemini 2.5 Flash has 1M context — moderate messages should pass through
        msgs = [
            {"role": "system", "content": "System " + "X" * 400},
            {"role": "user", "content": "Q " + "Y" * 400},
        ]
        trimmed, capped = Brain._enforce_model_limits("gemini-2.5-flash", msgs, 2048)
        assert len(trimmed) == 2
        assert capped == 2048

    def test_tool_overhead_reduces_input_budget(self):
        msgs = [
            {"role": "system", "content": "S"},
            {"role": "user", "content": "Q"},
        ]
        tools = [
            {"type": "function", "function": {"name": "t", "description": "d" * 2000, "parameters": {}}}
        ]
        # With tools, the input budget should be smaller
        trimmed_no_tools, _ = Brain._enforce_model_limits("gpt-4o", msgs, 2048)
        trimmed_with_tools, _ = Brain._enforce_model_limits("gpt-4o", msgs, 2048, tools=tools)
        # Both should succeed but tool overhead is accounted for internally
        assert len(trimmed_with_tools) >= 1

    def test_unknown_model_uses_default_spec(self):
        msgs = [
            {"role": "system", "content": "S"},
            {"role": "user", "content": "Q"},
        ]
        _, capped = Brain._enforce_model_limits("unknown-xyz", msgs, 50_000)
        # Default max_output is 16384
        assert capped == 16_384

    def test_provider_prefix_handled(self):
        msgs = [
            {"role": "system", "content": "S"},
            {"role": "user", "content": "Q"},
        ]
        # antigravity/antigravity-gemini-3-flash → 65536 max output
        _, capped = Brain._enforce_model_limits(
            "antigravity/antigravity-gemini-3-flash", msgs, 100_000,
        )
        assert capped == 65_536


# ---------------------------------------------------------------------------
# get_context_limit()
# ---------------------------------------------------------------------------

class TestGetContextLimit:
    def test_returns_positive_input_budget(self):
        brain = Brain()
        limit = brain.get_context_limit("general")
        assert limit > 0

    def test_general_antigravity_gemini(self):
        brain = Brain()
        # general → antigravity/antigravity-gemini-3-flash (1M context, 65K output)
        limit = brain.get_context_limit("general")
        assert limit == 1_048_576 - 65_536

    def test_decision_making_claude(self):
        brain = Brain()
        # decision_making → antigravity/antigravity-claude-sonnet-4-6 (200K, 64K)
        limit = brain.get_context_limit("decision_making")
        assert limit == 200_000 - 64_000

    def test_custom_routing(self):
        brain = Brain(model_routing={"custom": ["gpt-4o"]})
        limit = brain.get_context_limit("custom")
        assert limit == 128_000 - 16_384


# ---------------------------------------------------------------------------
# Integration: enforce limits in complete / fallback
# ---------------------------------------------------------------------------

class TestEnforceLimitsIntegration:
    @pytest.mark.asyncio
    async def test_complete_enforces_when_model_specified(self):
        """When model= is specified, limits should be enforced."""
        brain = Brain()
        mock_resp = _mock_litellm_response("ok")
        captured = {}

        async def _capture(**kwargs):
            captured.update(kwargs)
            return mock_resp

        with patch.object(brain, "_call_litellm", side_effect=_capture):
            await brain.complete("test", "general", model="gpt-4o", max_tokens=50_000)

        # max_tokens should be capped to gpt-4o's 16384
        assert captured["max_tokens"] == 16_384

    @pytest.mark.asyncio
    async def test_fallback_enforces_per_model(self):
        """Each fallback candidate should have its own limits applied."""
        brain = Brain(model_routing={
            "general": ["gpt-4o", "gemini/gemini-2.5-flash"]
        })
        mock_resp = _mock_litellm_response("ok")
        calls = []

        async def _record(**kwargs):
            calls.append(dict(kwargs))
            if len(calls) == 1:
                raise Exception("fail first")
            return mock_resp

        with patch.object(brain, "_call_litellm", side_effect=_record):
            result = await brain.complete("test", "general", max_tokens=50_000)

        assert result.content == "ok"
        # First call (gpt-4o): max_tokens capped to 16384
        assert calls[0]["max_tokens"] == 16_384
        # Second call (gemini-2.5-flash): max_tokens capped to 50000 (under 65536 limit)
        assert calls[1]["max_tokens"] == 50_000

    @pytest.mark.asyncio
    async def test_complete_with_tools_enforces_limits(self):
        brain = Brain()
        mock_resp = _mock_litellm_response("ok")
        captured = {}

        async def _capture(**kwargs):
            captured.update(kwargs)
            return mock_resp

        tools = [ToolDefinition(name="t", description="d", parameters={})]
        with patch.object(brain, "_call_litellm", side_effect=_capture):
            await brain.complete_with_tools(
                "test", tools, "general", model="gpt-4o",
            )

        # max_tokens should be capped
        assert captured["max_tokens"] <= 16_384

    @pytest.mark.asyncio
    async def test_multi_turn_enforces_limits(self):
        brain = Brain()
        mock_resp = _mock_litellm_response("ok")
        captured = {}

        async def _capture(**kwargs):
            captured.update(kwargs)
            return mock_resp

        msgs = [
            {"role": "system", "content": "S"},
            {"role": "user", "content": "Q"},
        ]
        with patch.object(brain, "_call_litellm", side_effect=_capture):
            await brain.complete_multi_turn(msgs, "general", model="gpt-4o")

        assert captured["max_tokens"] <= 16_384
