"""Tests for ReAct Agent Orchestrator and Tools."""

import json
import pytest

from core.agent.memory import MemoryManager
from core.agent.orchestrator import (
    AgentOrchestrator,
    ExecutionTrace,
    Step,
    TaskStatus,
)
from core.agent.tools import (
    ToolCategory,
    ToolDefinition,
    ToolResult,
    get_tool_definitions,
    get_tool_by_name,
    tools_for_llm,
    validate_tool_call,
)


# ===================================================================
# Tools tests
# ===================================================================


class TestToolDefinitions:
    def test_get_tool_definitions_returns_list(self):
        defs = get_tool_definitions()
        assert isinstance(defs, list)
        assert len(defs) >= 5

    def test_all_definitions_have_names(self):
        for td in get_tool_definitions():
            assert td.name
            assert td.description
            assert isinstance(td.category, ToolCategory)

    def test_get_tool_by_name_found(self):
        t = get_tool_by_name("clip_video")
        assert t is not None
        assert t.name == "clip_video"

    def test_get_tool_by_name_not_found(self):
        t = get_tool_by_name("nonexistent_tool")
        assert t is None

    def test_tools_for_llm_format(self):
        llm_tools = tools_for_llm()
        assert isinstance(llm_tools, list)
        for tool in llm_tools:
            assert tool["type"] == "function"
            assert "function" in tool
            fn = tool["function"]
            assert "name" in fn
            assert "description" in fn
            assert "parameters" in fn

    def test_validate_tool_call_valid(self):
        err = validate_tool_call("clip_video", {"url": "https://example.com"})
        assert err is None

    def test_validate_tool_call_missing_param(self):
        err = validate_tool_call("clip_video", {})
        assert err is not None
        assert "url" in err

    def test_validate_tool_call_unknown_tool(self):
        err = validate_tool_call("totally_fake", {})
        assert err is not None
        assert "Unknown" in err


class TestToolResult:
    def test_success_observation(self):
        r = ToolResult(tool_name="clip_video", success=True, data={"path": "/tmp/clip.mp4"})
        obs = r.to_observation()
        assert "clip_video" in obs
        assert "Success" in obs

    def test_error_observation(self):
        r = ToolResult(tool_name="clip_video", success=False, error="Network error")
        obs = r.to_observation()
        assert "Error" in obs
        assert "Network error" in obs


# ===================================================================
# Orchestrator tests
# ===================================================================


class TestAgentOrchestratorPlan:
    @pytest.mark.asyncio
    async def test_plan_clip_video_fallback(self):
        """With default LLM (returns empty), should use fallback plan."""
        orch = AgentOrchestrator()
        plan = await orch.plan_task({
            "type": "clip_video",
            "source_url": "https://youtube.com/watch?v=test",
            "niche": "gaming",
            "target_duration": 30,
        })
        assert plan["steps"]
        assert plan["task_type"] == "clip_video"
        assert any("download" in s["action"] for s in plan["steps"])

    @pytest.mark.asyncio
    async def test_plan_generate_video_fallback(self):
        orch = AgentOrchestrator()
        plan = await orch.plan_task({
            "type": "generate_video",
            "prompt": "A cat playing piano",
        })
        assert plan["steps"]
        assert any("generate" in s["action"] for s in plan["steps"])

    @pytest.mark.asyncio
    async def test_plan_publish_fallback(self):
        orch = AgentOrchestrator()
        plan = await orch.plan_task({
            "type": "publish",
            "video_path": "/tmp/clip.mp4",
            "platform": "tiktok",
            "account_id": 1,
        })
        assert plan["steps"]
        assert any("publish" in s["action"] for s in plan["steps"])

    @pytest.mark.asyncio
    async def test_plan_unknown_type_generic_fallback(self):
        orch = AgentOrchestrator()
        plan = await orch.plan_task({"type": "custom_task"})
        assert plan["steps"]
        assert plan["steps"][0]["action"] == "analyze"

    @pytest.mark.asyncio
    async def test_plan_uses_llm_response(self):
        llm_plan = [
            {"action": "step1", "tool": "clip_video", "params": {"url": "u"}, "description": "d"},
            {"action": "step2", "tool": "edit_video", "params": {}, "description": "d2"},
        ]

        async def mock_llm(messages, tools):
            return {"content": json.dumps(llm_plan)}

        orch = AgentOrchestrator(llm_fn=mock_llm)
        plan = await orch.plan_task({"type": "clip_video"})
        assert len(plan["steps"]) == 2
        assert plan["steps"][0]["action"] == "step1"


class TestAgentOrchestratorExecute:
    @pytest.mark.asyncio
    async def test_execute_completes_successfully(self):
        """All steps succeed → status COMPLETED."""
        llm_plan = [
            {"action": "download", "tool": "clip_video", "params": {"url": "x"}, "description": "dl"},
        ]

        async def mock_llm(messages, tools):
            return {"content": json.dumps(llm_plan)}

        async def mock_executor(name, params):
            return ToolResult(tool_name=name, success=True, data={"path": "/tmp/out.mp4"})

        orch = AgentOrchestrator(llm_fn=mock_llm, tool_executor=mock_executor)
        trace = await orch.execute_task({"type": "clip_video", "source_url": "x"})

        assert trace.status == TaskStatus.COMPLETED
        assert len(trace.steps) == 1
        assert trace.steps[0].status == "done"
        assert trace.duration > 0

    @pytest.mark.asyncio
    async def test_execute_step_failure_aborts(self):
        """Step fails and LLM says don't continue → FAILED."""
        llm_calls = []

        async def mock_llm(messages, tools):
            llm_calls.append(messages)
            # First call: plan
            if len(llm_calls) == 1:
                return {"content": json.dumps([
                    {"action": "download", "tool": "clip_video", "params": {"url": "x"}, "description": "dl"},
                    {"action": "edit", "tool": "edit_video", "params": {}, "description": "ed"},
                ])}
            # Second call: reason (proceed = yes)
            if len(llm_calls) == 2:
                return {"content": '{"proceed": true}'}
            # Third call: should_continue_after_error = no
            return {"content": '{"continue": false}'}

        async def mock_executor(name, params):
            return ToolResult(tool_name=name, success=False, error="Network timeout")

        orch = AgentOrchestrator(llm_fn=mock_llm, tool_executor=mock_executor)
        trace = await orch.execute_task({"type": "clip_video"})

        assert trace.status == TaskStatus.FAILED
        assert "Network timeout" in (trace.error or "")

    @pytest.mark.asyncio
    async def test_execute_step_failure_continues(self):
        """Step fails but LLM says continue → remaining steps run."""
        call_count = [0]

        async def mock_llm(messages, tools):
            call_count[0] += 1
            if call_count[0] == 1:
                return {"content": json.dumps([
                    {"action": "a1", "tool": "clip_video", "params": {"url": "x"}, "description": ""},
                    {"action": "a2", "tool": "edit_video", "params": {"video_path": "v", "operations": []}, "description": ""},
                ])}
            # Reason or continue checks
            return {"content": '{"proceed": true, "continue": true}'}

        executor_calls = []

        async def mock_executor(name, params):
            executor_calls.append(name)
            if name == "clip_video":
                return ToolResult(tool_name=name, success=False, error="oops")
            return ToolResult(tool_name=name, success=True, data="ok")

        orch = AgentOrchestrator(llm_fn=mock_llm, tool_executor=mock_executor)
        trace = await orch.execute_task({"type": "clip_video"})

        assert trace.status == TaskStatus.COMPLETED
        assert len(executor_calls) == 2

    @pytest.mark.asyncio
    async def test_execute_max_iterations(self):
        """Exceed max iterations → FAILED."""
        many_steps = [
            {"action": f"step{i}", "tool": "clip_video", "params": {"url": "x"}, "description": ""}
            for i in range(20)
        ]

        async def mock_llm(messages, tools):
            return {"content": json.dumps(many_steps)}

        async def mock_executor(name, params):
            return ToolResult(tool_name=name, success=True, data="ok")

        orch = AgentOrchestrator(llm_fn=mock_llm, tool_executor=mock_executor, max_iterations=3)
        trace = await orch.execute_task({"type": "test"})

        assert trace.status == TaskStatus.FAILED
        assert "Max iterations" in (trace.error or "")

    @pytest.mark.asyncio
    async def test_execute_exception_in_llm(self):
        """Exception during execution → FAILED with error captured."""
        async def broken_llm(messages, tools):
            raise RuntimeError("LLM is down")

        orch = AgentOrchestrator(llm_fn=broken_llm)
        trace = await orch.execute_task({"type": "test"})
        assert trace.status == TaskStatus.FAILED
        assert "LLM is down" in (trace.error or "")

    @pytest.mark.asyncio
    async def test_execute_step_without_tool(self):
        """Steps with no tool (analysis/reasoning) are marked done."""
        async def mock_llm(messages, tools):
            return {"content": json.dumps([
                {"action": "think", "tool": None, "params": {}, "description": "reasoning step"},
            ])}

        orch = AgentOrchestrator(llm_fn=mock_llm)
        trace = await orch.execute_task({"type": "test"})
        assert trace.status == TaskStatus.COMPLETED
        assert trace.steps[0].status == "done"


class TestExecuteSingleStep:
    @pytest.mark.asyncio
    async def test_valid_tool_call(self):
        async def mock_executor(name, params):
            return ToolResult(tool_name=name, success=True, data="clipped")

        orch = AgentOrchestrator(tool_executor=mock_executor)
        result = await orch.execute_single_step("clip_video", {"url": "https://yt.com"})
        assert result.success
        assert result.data == "clipped"

    @pytest.mark.asyncio
    async def test_invalid_tool_call(self):
        orch = AgentOrchestrator()
        result = await orch.execute_single_step("clip_video", {})
        assert not result.success
        assert "url" in result.error.lower()

    @pytest.mark.asyncio
    async def test_unknown_tool(self):
        orch = AgentOrchestrator()
        result = await orch.execute_single_step("nonexistent", {})
        assert not result.success
        assert "Unknown" in result.error


class TestExecutionTrace:
    def test_duration_calculation(self):
        trace = ExecutionTrace(
            task={},
            started_at=100.0,
            finished_at=105.5,
        )
        assert trace.duration == pytest.approx(5.5)

    def test_duration_zero_when_not_finished(self):
        trace = ExecutionTrace(task={})
        assert trace.duration == 0.0


class TestStep:
    def test_defaults(self):
        s = Step(action="download")
        assert s.tool is None
        assert s.params == {}
        assert s.status == "pending"
        assert s.result is None


# ===================================================================
# Memory integration tests
# ===================================================================


class TestOrchestratorMemoryIntegration:
    @pytest.mark.asyncio
    async def test_memory_context_injected(self):
        """Memory context is injected into the task before planning."""
        memory = MemoryManager()
        await memory.store("niche:gaming:playbook", "Focus on FPS", shared=True)

        llm_plan = [
            {"action": "gen", "tool": "generate_video", "params": {"prompt": "test"}, "description": ""},
        ]

        async def mock_llm(messages, tools):
            return {"content": json.dumps(llm_plan)}

        async def mock_executor(name, params):
            return ToolResult(tool_name=name, success=True, data="ok")

        orch = AgentOrchestrator(
            llm_fn=mock_llm,
            tool_executor=mock_executor,
            memory=memory,
        )
        trace = await orch.execute_task({
            "type": "generate_video",
            "niche": "gaming",
        })
        assert trace.status == TaskStatus.COMPLETED
        # Context should have been injected
        assert trace.task.get("_injected_context") is not None

    @pytest.mark.asyncio
    async def test_memory_records_conversation(self):
        """Memory records user messages and assistant responses."""
        memory = MemoryManager()

        llm_plan = [
            {"action": "analyze", "tool": None, "params": {}, "description": "think"},
        ]

        async def mock_llm(messages, tools):
            return {"content": json.dumps(llm_plan)}

        orch = AgentOrchestrator(llm_fn=mock_llm, memory=memory)
        await orch.execute_task({"type": "trend_analysis"})

        # Should have recorded messages
        assert memory.conversation.turn_count >= 2  # user + assistant

    @pytest.mark.asyncio
    async def test_memory_observations_saved(self):
        """Tool observations are saved to conversation history."""
        memory = MemoryManager()

        llm_plan = [
            {"action": "clip", "tool": "clip_video", "params": {"url": "x"}, "description": "dl"},
        ]

        async def mock_llm(messages, tools):
            return {"content": json.dumps(llm_plan)}

        async def mock_executor(name, params):
            return ToolResult(tool_name=name, success=True, data="clipped!")

        orch = AgentOrchestrator(
            llm_fn=mock_llm,
            tool_executor=mock_executor,
            memory=memory,
        )
        await orch.execute_task({"type": "clip_video"})

        # Should have observation in conversation
        obs_turns = [
            t for t in memory.conversation.turns
            if "Observation" in t["content"]
        ]
        assert len(obs_turns) >= 1

    @pytest.mark.asyncio
    async def test_memory_stores_task_result(self):
        """Completed tasks are persisted to long-term memory."""
        memory = MemoryManager()

        async def mock_llm(messages, tools):
            return {"content": json.dumps([
                {"action": "a", "tool": None, "params": {}, "description": "d"},
            ])}

        orch = AgentOrchestrator(llm_fn=mock_llm, memory=memory)
        await orch.execute_task({"type": "test_task"})

        # Should have stored task result
        entries = await memory.list_by_context("task_history")
        assert len(entries) >= 1
        assert "completed" in entries[0].value

    @pytest.mark.asyncio
    async def test_memory_stores_job_id(self):
        """Job ID is stored in short-term memory."""
        memory = MemoryManager()

        async def mock_llm(messages, tools):
            return {"content": json.dumps([
                {"action": "a", "tool": None, "params": {}, "description": "d"},
            ])}

        orch = AgentOrchestrator(llm_fn=mock_llm, memory=memory)
        await orch.execute_task({"type": "test", "job_id": "job-999"})

        val = await memory.get_short_term("current_job")
        assert val == "job-999"


# ===================================================================
# Memory tool handler tests
# ===================================================================


class TestMemoryToolHandlers:
    @pytest.mark.asyncio
    async def test_store_memory_tool(self):
        """store_memory tool dispatches to MemoryManager."""
        memory = MemoryManager()

        llm_plan = [
            {
                "action": "remember",
                "tool": "store_memory",
                "params": {"key": "best_niche", "value": "gaming", "context": "learning"},
                "description": "Save preference",
            },
        ]

        async def mock_llm(messages, tools):
            return {"content": json.dumps(llm_plan)}

        orch = AgentOrchestrator(llm_fn=mock_llm, memory=memory)
        trace = await orch.execute_task({"type": "general"})

        assert trace.status == TaskStatus.COMPLETED
        val = await memory.retrieve("best_niche")
        assert val == "gaming"

    @pytest.mark.asyncio
    async def test_recall_memory_tool(self):
        """recall_memory tool retrieves from MemoryManager."""
        memory = MemoryManager()
        await memory.store("saved_key", "saved_value")

        llm_plan = [
            {
                "action": "recall",
                "tool": "recall_memory",
                "params": {"key": "saved_key"},
                "description": "Recall saved info",
            },
        ]

        async def mock_llm(messages, tools):
            return {"content": json.dumps(llm_plan)}

        orch = AgentOrchestrator(llm_fn=mock_llm, memory=memory)
        trace = await orch.execute_task({"type": "general"})

        assert trace.status == TaskStatus.COMPLETED
        assert trace.steps[0].result is not None
        assert trace.steps[0].result.data == "saved_value"

    @pytest.mark.asyncio
    async def test_recall_memory_missing_key(self):
        """recall_memory returns 'No memory found' for missing keys."""
        memory = MemoryManager()

        llm_plan = [
            {
                "action": "recall",
                "tool": "recall_memory",
                "params": {"key": "nonexistent"},
                "description": "",
            },
        ]

        async def mock_llm(messages, tools):
            return {"content": json.dumps(llm_plan)}

        orch = AgentOrchestrator(llm_fn=mock_llm, memory=memory)
        trace = await orch.execute_task({"type": "general"})

        assert trace.steps[0].result.success is True
        assert "No memory found" in trace.steps[0].result.data

    @pytest.mark.asyncio
    async def test_store_memory_requires_key_and_value(self):
        """store_memory fails without required params."""
        memory = MemoryManager()

        llm_plan = [
            {
                "action": "remember",
                "tool": "store_memory",
                "params": {"key": "only_key"},
                "description": "",
            },
        ]

        async def mock_llm(messages, tools):
            return {"content": json.dumps(llm_plan)}

        orch = AgentOrchestrator(llm_fn=mock_llm, memory=memory)
        trace = await orch.execute_task({"type": "general"})

        assert trace.steps[0].result.success is False
        assert "required" in trace.steps[0].result.error

    @pytest.mark.asyncio
    async def test_recall_memory_requires_key(self):
        """recall_memory fails without key param."""
        memory = MemoryManager()

        llm_plan = [
            {
                "action": "recall",
                "tool": "recall_memory",
                "params": {},
                "description": "",
            },
        ]

        async def mock_llm(messages, tools):
            return {"content": json.dumps(llm_plan)}

        orch = AgentOrchestrator(llm_fn=mock_llm, memory=memory)
        trace = await orch.execute_task({"type": "general"})

        assert trace.steps[0].result.success is False
        assert "required" in trace.steps[0].result.error

    @pytest.mark.asyncio
    async def test_memory_tools_without_memory_use_default_executor(self):
        """Without memory, memory tools fall through to default executor."""
        async def mock_llm(messages, tools):
            return {"content": json.dumps([
                {"action": "recall", "tool": "recall_memory", "params": {"key": "x"}, "description": ""},
            ])}

        calls = []

        async def mock_executor(name, params):
            calls.append(name)
            return ToolResult(tool_name=name, success=True, data="fallback")

        orch = AgentOrchestrator(llm_fn=mock_llm, tool_executor=mock_executor)
        trace = await orch.execute_task({"type": "general"})

        assert "recall_memory" in calls  # went to default executor


# ---------------------------------------------------------------------------
# Brain auto-sync budget
# ---------------------------------------------------------------------------

class TestOrchestratorBrainAutoSync:
    """Verify the orchestrator auto-syncs context budget from Brain."""

    @pytest.mark.asyncio
    async def test_auto_sync_budget_from_brain(self):
        memory = MemoryManager(agent_id="test")

        # Mock brain with get_context_limit
        class MockBrain:
            def get_context_limit(self, task_type):
                return 500_000  # simulate a big model

        async def mock_llm(messages, tools):
            return {"content": ""}

        orch = AgentOrchestrator(
            llm_fn=mock_llm,
            memory=memory,
            brain=MockBrain(),
        )
        await orch.execute_task({"type": "script_writing"})

        # Memory context window should now reflect the brain's budget
        assert memory.context_window.max_tokens == 500_000

    @pytest.mark.asyncio
    async def test_no_brain_keeps_default_budget(self):
        memory = MemoryManager(agent_id="test", context_window_tokens=8000)

        async def mock_llm(messages, tools):
            return {"content": ""}

        orch = AgentOrchestrator(llm_fn=mock_llm, memory=memory)
        await orch.execute_task({"type": "general"})

        # Should keep the default budget
        assert memory.context_window.max_tokens == 8000
