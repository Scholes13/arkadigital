"""ReAct Agent Orchestrator.

Implements the Reason → Act → Observe loop for task execution.

The orchestrator:
1. Receives a task description
2. Asks the LLM to plan step-by-step actions
3. Executes each step by dispatching to tools
4. Feeds observations back to the LLM for the next decision
5. Continues until the task is complete or max iterations reached

All external calls (LLM, tools) are injected or mocked for testability.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Awaitable

from core.agent.tools import (
    ToolResult,
    get_tool_definitions,
    validate_tool_call,
    tools_for_llm,
)

logger = logging.getLogger(__name__)

# Max iterations to prevent runaway loops
MAX_ITERATIONS = 15

# Import MemoryManager type for optional dependency
try:
    from core.agent.memory import MemoryManager
except ImportError:  # pragma: no cover
    MemoryManager = None  # type: ignore[assignment,misc]


class TaskStatus(str, Enum):
    PENDING = "pending"
    PLANNING = "planning"
    EXECUTING = "executing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class Step:
    """A single step in the execution plan."""

    action: str
    tool: str | None = None
    params: dict[str, Any] = field(default_factory=dict)
    description: str = ""
    status: str = "pending"  # pending | running | done | failed
    result: ToolResult | None = None


@dataclass
class ExecutionTrace:
    """Full trace of an orchestrator run."""

    task: dict[str, Any]
    steps: list[Step] = field(default_factory=list)
    status: TaskStatus = TaskStatus.PENDING
    started_at: float = 0.0
    finished_at: float = 0.0
    iterations: int = 0
    error: str | None = None

    @property
    def duration(self) -> float:
        if self.finished_at and self.started_at:
            return self.finished_at - self.started_at
        return 0.0


class AgentOrchestrator:
    """ReAct-style agent that plans and executes tasks.

    Usage::

        orch = AgentOrchestrator()
        plan = await orch.plan_task({"type": "clip_video", "source_url": "..."})
        trace = await orch.execute_task({"type": "clip_video", ...})
    """

    def __init__(
        self,
        llm_fn: Callable[..., Awaitable[dict[str, Any]]] | None = None,
        tool_executor: Callable[..., Awaitable[ToolResult]] | None = None,
        max_iterations: int = MAX_ITERATIONS,
        memory: Any | None = None,
        brain: Any | None = None,
    ) -> None:
        """
        Args:
            llm_fn: Async callable that takes (messages, tools) and returns
                     an LLM response dict with "content" and optional "tool_calls".
            tool_executor: Async callable that executes (tool_name, params) → ToolResult.
            max_iterations: Safety limit on ReAct loop iterations.
            memory: Optional MemoryManager for context injection and persistence.
            brain: Optional Brain instance for auto-syncing context budget.
        """
        self._llm_fn = llm_fn or self._default_llm
        self._tool_executor = tool_executor or self._default_tool_executor
        self._max_iterations = max_iterations
        self._memory = memory
        self._brain = brain

    # -- public API ----------------------------------------------------------

    async def plan_task(self, task: dict[str, Any]) -> dict[str, Any]:
        """Generate a step-by-step plan for a task using the LLM.

        Returns a dict with:
          - steps: list of planned step dicts
          - task_type: the task type
          - estimated_steps: count of steps
        """
        messages = [
            {
                "role": "system",
                "content": (
                    "You are a planning agent. Given a task, produce a JSON array of steps. "
                    "Each step has: action (string), tool (string, the tool to call), "
                    "params (object, tool parameters), description (string). "
                    "Output ONLY valid JSON."
                ),
            },
            {
                "role": "user",
                "content": f"Plan the following task:\n{json.dumps(task, indent=2)}",
            },
        ]

        response = await self._llm_fn(messages, None)
        steps = self._parse_plan(response, task)
        return {
            "steps": steps,
            "task_type": task.get("type", "unknown"),
            "estimated_steps": len(steps),
        }

    async def execute_task(self, task: dict[str, Any]) -> ExecutionTrace:
        """Execute a task using the ReAct loop.

        Reason → Act → Observe → Repeat until done or max iterations.

        If a MemoryManager is attached, context is injected before planning
        and observations are saved to memory after each step.
        """
        trace = ExecutionTrace(
            task=task,
            status=TaskStatus.PLANNING,
            started_at=time.time(),
        )

        try:
            # Inject context from memory before planning
            if self._memory:
                task_type = task.get("type", "general")
                niche_id = task.get("niche") or task.get("niche_id")

                # Auto-sync context budget from Brain's model limits
                if self._brain:
                    context_limit = self._brain.get_context_limit(task_type)
                    self._memory.set_context_budget(context_limit)
                    logger.debug(
                        "Auto-synced context budget to %d tokens for task %s",
                        context_limit, task_type,
                    )

                # Upgrade conversation summary with LLM if available
                await self._memory.conversation.compress_with_llm()

                context = await self._memory.get_context_for_task(
                    task_type, niche_id=niche_id,
                )
                if context:
                    task["_injected_context"] = context
                # Record the task in conversation history
                self._memory.add_user_message(
                    f"Executing task: {json.dumps(task, default=str)}"
                )
                # Store current job in short-term memory
                job_id = task.get("job_id") or task.get("id")
                if job_id:
                    await self._memory.store_short_term(
                        "current_job", str(job_id), ttl=3600,
                    )

            # Step 1: Plan
            plan = await self.plan_task(task)
            for step_dict in plan["steps"]:
                trace.steps.append(Step(
                    action=step_dict.get("action", ""),
                    tool=step_dict.get("tool"),
                    params=step_dict.get("params", {}),
                    description=step_dict.get("description", ""),
                ))

            trace.status = TaskStatus.EXECUTING

            # Step 2: Execute with ReAct loop
            observations: list[str] = []
            for i, step in enumerate(trace.steps):
                if trace.iterations >= self._max_iterations:
                    trace.error = f"Max iterations ({self._max_iterations}) reached"
                    trace.status = TaskStatus.FAILED
                    break

                trace.iterations += 1
                step.status = "running"

                # Reason: should we proceed with this step?
                proceed = await self._reason(step, observations, task)
                if not proceed:
                    step.status = "skipped"
                    continue

                # Act: execute the tool
                if step.tool:
                    result = await self._act(step.tool, step.params)
                    step.result = result
                    step.status = "done" if result.success else "failed"

                    # Observe: capture result for next iteration
                    observation = self._observe(step, result)
                    observations.append(observation)

                    # Save observation to memory
                    if self._memory:
                        self._memory.add_observation(step.action, observation)

                    if not result.success:
                        # Ask LLM if we should continue or abort
                        should_continue = await self._should_continue_after_error(
                            step, result, observations, task
                        )
                        if not should_continue:
                            trace.error = f"Step '{step.action}' failed: {result.error}"
                            trace.status = TaskStatus.FAILED
                            break
                else:
                    step.status = "done"

            if trace.status == TaskStatus.EXECUTING:
                trace.status = TaskStatus.COMPLETED

            # Record completion in memory
            if self._memory:
                summary = (
                    f"Task {task.get('type', 'unknown')} "
                    f"{'completed' if trace.status == TaskStatus.COMPLETED else 'failed'} "
                    f"in {trace.iterations} iterations ({trace.duration:.1f}s)"
                )
                self._memory.add_assistant_message(summary)
                # Persist task result to long-term memory
                task_key = f"task_result:{task.get('type', 'unknown')}:{int(time.time())}"
                await self._memory.store(
                    task_key, summary, context="task_history",
                )

        except Exception as exc:
            trace.error = str(exc)
            trace.status = TaskStatus.FAILED
            logger.exception("Orchestrator error: %s", exc)

        trace.finished_at = time.time()
        return trace

    async def execute_single_step(
        self,
        tool_name: str,
        params: dict[str, Any],
    ) -> ToolResult:
        """Execute a single tool call directly (no planning)."""
        validation_error = validate_tool_call(tool_name, params)
        if validation_error:
            return ToolResult(
                tool_name=tool_name,
                success=False,
                error=validation_error,
            )
        return await self._act(tool_name, params)

    # -- ReAct internals -----------------------------------------------------

    async def _reason(
        self,
        step: Step,
        observations: list[str],
        task: dict[str, Any],
    ) -> bool:
        """Reason about whether to proceed with the current step.

        Returns True to proceed, False to skip.
        """
        if not observations:
            return True  # First step, always proceed

        messages = [
            {
                "role": "system",
                "content": (
                    "You are evaluating whether to proceed with the next step "
                    "of a task. Given previous observations and the next planned step, "
                    'respond with JSON: {"proceed": true/false, "reason": "..."}.'
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Task: {json.dumps(task)}\n"
                    f"Previous observations:\n" +
                    "\n".join(observations[-3:]) +
                    f"\n\nNext step: {step.action} — {step.description}\n"
                    "Should we proceed?"
                ),
            },
        ]

        response = await self._llm_fn(messages, None)
        content = response.get("content", "")

        # Default: proceed unless LLM explicitly says no
        try:
            parsed = json.loads(content)
            if isinstance(parsed, dict):
                return parsed.get("proceed", True)
            return True
        except (json.JSONDecodeError, TypeError):
            return True

    async def _act(self, tool_name: str, params: dict[str, Any]) -> ToolResult:
        """Execute a tool action.

        Memory tools (store_memory, recall_memory) are handled internally
        via the attached MemoryManager if available.
        """
        # Handle memory tools internally
        if self._memory and tool_name == "store_memory":
            return await self._handle_store_memory(params)
        if self._memory and tool_name == "recall_memory":
            return await self._handle_recall_memory(params)

        logger.info("Acting: %s(%s)", tool_name, params)
        try:
            result = await self._tool_executor(tool_name, params)
            return result
        except Exception as exc:
            logger.error("Tool %s failed: %s", tool_name, exc)
            return ToolResult(
                tool_name=tool_name,
                success=False,
                error=str(exc),
            )

    def _observe(self, step: Step, result: ToolResult) -> str:
        """Format a step result as an observation string."""
        return (
            f"Step '{step.action}' ({step.tool}): "
            f"{result.to_observation()}"
        )

    async def _should_continue_after_error(
        self,
        step: Step,
        result: ToolResult,
        observations: list[str],
        task: dict[str, Any],
    ) -> bool:
        """Ask LLM whether to continue after a step failure."""
        messages = [
            {
                "role": "system",
                "content": (
                    "A step in the task execution has failed. "
                    "Decide if the remaining steps can still proceed. "
                    'Respond with JSON: {"continue": true/false, "reason": "..."}.'
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Task: {json.dumps(task)}\n"
                    f"Failed step: {step.action}\n"
                    f"Error: {result.error}\n"
                    f"Previous observations:\n" +
                    "\n".join(observations[-3:])
                ),
            },
        ]

        response = await self._llm_fn(messages, None)
        content = response.get("content", "")

        try:
            parsed = json.loads(content)
            return parsed.get("continue", False)
        except (json.JSONDecodeError, TypeError):
            return False  # Default: abort on error

    # -- plan parsing --------------------------------------------------------

    def _parse_plan(
        self,
        response: dict[str, Any],
        task: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Parse the LLM plan response into a list of step dicts.

        Falls back to a default plan if parsing fails.
        """
        content = response.get("content", "")

        try:
            steps = json.loads(content)
            if isinstance(steps, list) and len(steps) > 0:
                return steps
        except (json.JSONDecodeError, TypeError):
            pass

        # Fallback: generate a default plan based on task type
        return self._default_plan(task)

    def _default_plan(self, task: dict[str, Any]) -> list[dict[str, Any]]:
        """Generate a fallback plan based on task type."""
        task_type = task.get("type", "")

        if task_type == "clip_video":
            return [
                {
                    "action": "download_source",
                    "tool": "clip_video",
                    "params": {
                        "url": task.get("source_url", ""),
                    },
                    "description": "Download the source video from YouTube",
                },
                {
                    "action": "edit_video",
                    "tool": "edit_video",
                    "params": {
                        "video_path": "downloaded_video.mp4",
                        "operations": ["crop_vertical", "trim"],
                    },
                    "description": "Edit video for vertical format",
                },
            ]

        if task_type == "generate_video":
            return [
                {
                    "action": "generate",
                    "tool": "generate_video",
                    "params": {
                        "prompt": task.get("prompt", ""),
                    },
                    "description": "Generate AI video from prompt",
                },
            ]

        if task_type == "publish":
            return [
                {
                    "action": "publish",
                    "tool": "publish_content",
                    "params": {
                        "video_path": task.get("video_path", ""),
                        "platform": task.get("platform", ""),
                        "account_id": task.get("account_id", 0),
                    },
                    "description": "Publish content to platform",
                },
            ]

        # Generic fallback
        return [
            {
                "action": "analyze",
                "tool": None,
                "params": {},
                "description": f"Analyze task: {task_type}",
            },
        ]

    # -- memory tool handlers --------------------------------------------------

    async def _handle_store_memory(self, params: dict[str, Any]) -> ToolResult:
        """Handle the store_memory tool via the attached MemoryManager.

        Supports a ``shared`` param so agents can explicitly write to
        shared scope (e.g. niche data) or agent-private scope (default).
        """
        key = params.get("key", "")
        value = params.get("value", "")
        context = params.get("context", "")
        shared = str(params.get("shared", "false")).lower() in ("true", "1", "yes")

        if not key or not value:
            return ToolResult(
                tool_name="store_memory",
                success=False,
                error="Both 'key' and 'value' are required",
            )

        try:
            await self._memory.store(key, value, context=context, shared=shared)
            scope_label = "shared" if shared else f"agent:{self._memory.agent_id}"
            return ToolResult(
                tool_name="store_memory",
                success=True,
                data=f"Stored memory: {key} (scope: {scope_label})",
            )
        except Exception as exc:
            return ToolResult(
                tool_name="store_memory",
                success=False,
                error=str(exc),
            )

    async def _handle_recall_memory(self, params: dict[str, Any]) -> ToolResult:
        """Handle the recall_memory tool via the attached MemoryManager.

        Retrieves from agent-private scope first, then shared scope.
        """
        key = params.get("key", "")

        if not key:
            return ToolResult(
                tool_name="recall_memory",
                success=False,
                error="'key' is required",
            )

        try:
            value = await self._memory.retrieve(key)
            if value is None:
                return ToolResult(
                    tool_name="recall_memory",
                    success=True,
                    data=f"No memory found for key: {key}",
                )
            return ToolResult(
                tool_name="recall_memory",
                success=True,
                data=value,
            )
        except Exception as exc:
            return ToolResult(
                tool_name="recall_memory",
                success=False,
                error=str(exc),
            )

    # -- defaults (used in tests / when no injection) ------------------------

    @staticmethod
    async def _default_llm(
        messages: list[dict[str, Any]],
        tools: Any | None,
    ) -> dict[str, Any]:
        """Default LLM that returns empty content (for plan fallback)."""
        return {"content": ""}

    @staticmethod
    async def _default_tool_executor(
        tool_name: str,
        params: dict[str, Any],
    ) -> ToolResult:
        """Default tool executor that returns a not-implemented error."""
        return ToolResult(
            tool_name=tool_name,
            success=False,
            error="No tool executor configured",
        )
