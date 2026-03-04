"""Tool definitions for the ReAct Agent.

Each tool is a callable that the orchestrator can dispatch to.
Tools wrap the underlying engines and services.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Awaitable

logger = logging.getLogger(__name__)


class ToolCategory(str, Enum):
    CLIP = "clip"
    VIDEO_GEN = "video_gen"
    PUBLISH = "publish"
    ANALYTICS = "analytics"
    MEMORY = "memory"
    SEARCH = "search"


@dataclass
class ToolDefinition:
    """Describes a tool the agent can invoke."""

    name: str
    description: str
    category: ToolCategory
    parameters: dict[str, Any] = field(default_factory=dict)
    required_params: list[str] = field(default_factory=list)


@dataclass
class ToolResult:
    """Result from executing a tool."""

    tool_name: str
    success: bool
    data: Any = None
    error: str | None = None

    def to_observation(self) -> str:
        """Format as an observation string for the ReAct loop."""
        if self.success:
            return f"[{self.tool_name}] Success: {self.data}"
        return f"[{self.tool_name}] Error: {self.error}"


# ---------------------------------------------------------------------------
# Tool registry
# ---------------------------------------------------------------------------

# Default tool definitions (the agent sees these descriptions)
TOOL_DEFINITIONS: list[ToolDefinition] = [
    ToolDefinition(
        name="clip_video",
        description="Download and clip a segment from a YouTube video.",
        category=ToolCategory.CLIP,
        parameters={
            "url": "string — YouTube URL",
            "start": "float — start time in seconds (optional)",
            "end": "float — end time in seconds (optional)",
            "output_dir": "string — output directory (optional)",
        },
        required_params=["url"],
    ),
    ToolDefinition(
        name="generate_video",
        description="Generate an AI video from a text prompt using the video gen router.",
        category=ToolCategory.VIDEO_GEN,
        parameters={
            "prompt": "string — generation prompt",
            "model": "string — model name (optional, auto-selected if omitted)",
            "duration": "int — target duration in seconds (optional)",
        },
        required_params=["prompt"],
    ),
    ToolDefinition(
        name="publish_content",
        description="Publish a video to a social media platform.",
        category=ToolCategory.PUBLISH,
        parameters={
            "video_path": "string — path to video file",
            "platform": "string — target platform (tiktok, youtube, instagram, facebook)",
            "account_id": "int — account ID to publish from",
            "caption": "string — post caption",
            "hashtags": "list[string] — hashtags to include",
        },
        required_params=["video_path", "platform", "account_id"],
    ),
    ToolDefinition(
        name="analyze_trends",
        description="Analyze current trending topics for a niche on a platform.",
        category=ToolCategory.ANALYTICS,
        parameters={
            "niche": "string — niche slug",
            "platform": "string — platform to check (optional)",
        },
        required_params=["niche"],
    ),
    ToolDefinition(
        name="get_credit_snapshot",
        description="Get current credit/budget snapshot for all video gen accounts.",
        category=ToolCategory.ANALYTICS,
        parameters={},
        required_params=[],
    ),
    ToolDefinition(
        name="search_youtube",
        description="Search YouTube for videos matching a query.",
        category=ToolCategory.SEARCH,
        parameters={
            "query": "string — search query",
            "max_results": "int — max results to return (default 10)",
        },
        required_params=["query"],
    ),
    ToolDefinition(
        name="edit_video",
        description="Apply edits to a video (crop, trim, add captions, watermark).",
        category=ToolCategory.CLIP,
        parameters={
            "video_path": "string — path to source video",
            "operations": "list — editing operations to apply",
        },
        required_params=["video_path", "operations"],
    ),
    ToolDefinition(
        name="store_memory",
        description=(
            "Store information in the agent's memory. "
            "Set shared=true to make it visible to all agents "
            "(e.g. niche data, hashtags). Default is agent-private."
        ),
        category=ToolCategory.MEMORY,
        parameters={
            "key": "string — memory key",
            "value": "string — value to store",
            "context": "string — context label (optional)",
            "shared": "string — 'true' to share with all agents, 'false' for private (default: false)",
        },
        required_params=["key", "value"],
    ),
    ToolDefinition(
        name="recall_memory",
        description="Retrieve information from the agent's memory.",
        category=ToolCategory.MEMORY,
        parameters={
            "key": "string — memory key to look up",
        },
        required_params=["key"],
    ),
]


def get_tool_definitions() -> list[ToolDefinition]:
    """Return all available tool definitions."""
    return TOOL_DEFINITIONS.copy()


def get_tool_by_name(name: str) -> ToolDefinition | None:
    """Look up a tool definition by name."""
    for tool in TOOL_DEFINITIONS:
        return next((t for t in TOOL_DEFINITIONS if t.name == name), None)
    return None


def tools_for_llm() -> list[dict[str, Any]]:
    """Format tool definitions for LLM function-calling API."""
    results = []
    for tool in TOOL_DEFINITIONS:
        properties = {}
        for param_name, param_desc in tool.parameters.items():
            properties[param_name] = {
                "type": "string",
                "description": param_desc,
            }
        results.append({
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": {
                    "type": "object",
                    "properties": properties,
                    "required": tool.required_params,
                },
            },
        })
    return results


def validate_tool_call(name: str, params: dict[str, Any]) -> str | None:
    """Validate a tool call. Returns an error message or None if valid."""
    tool = next((t for t in TOOL_DEFINITIONS if t.name == name), None)
    if tool is None:
        return f"Unknown tool: {name}"
    for req in tool.required_params:
        if req not in params:
            return f"Missing required parameter: {req}"
    return None
