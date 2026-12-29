"""Tool decorator and registry for dynamic MCP tools."""

from dataclasses import dataclass
from typing import Callable

from mcp.types import ToolAnnotations

# Every tool here only reads; WEB tools also reach the open internet.
WEB = ToolAnnotations(read_only_hint=True, open_world_hint=True)
LOCAL = ToolAnnotations(read_only_hint=True, open_world_hint=False)


@dataclass
class ToolDefinition:
    name: str
    description: str
    func: Callable
    annotations: ToolAnnotations


class ToolRegistry:
    _tools: dict[str, ToolDefinition] = {}

    @classmethod
    def register(cls, definition: ToolDefinition):
        cls._tools[definition.name] = definition

    @classmethod
    def get_all(cls) -> dict[str, ToolDefinition]:
        return cls._tools.copy()


def tool(name: str, description: str, annotations: ToolAnnotations):
    """Decorator to register a function as an MCP tool.

    The MCP SDK builds the input schema from the function signature, so describe
    parameters with `Annotated[..., Field(description=...)]` and constrain them with
    `Literal[...]` or `Field(ge=..., le=...)`. Raise `ToolError` for expected failures
    so the client gets an error result with a readable message.

    Usage:
        @tool(name="my_tool", description="Does something useful", annotations=LOCAL)
        def my_tool(input: Annotated[str, Field(description="The input")]) -> str:
            return f"Processed: {input}"
    """

    def decorator(func: Callable) -> Callable:
        ToolRegistry.register(ToolDefinition(name, description, func, annotations))
        return func

    return decorator
