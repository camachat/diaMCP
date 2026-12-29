"""Built-in tools for the MCP server."""

import ast
import datetime
import math
import operator
import zoneinfo
from typing import Annotated

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from tools.base import LOCAL, tool


@tool(name="get_time", description="Get the current date and time", annotations=LOCAL)
def get_time(
    timezone: Annotated[
        str, Field(description="IANA timezone (e.g., 'UTC', 'America/New_York')")
    ] = "UTC",
) -> str:
    if timezone == "UTC":
        tz = datetime.timezone.utc
    else:
        try:
            tz = zoneinfo.ZoneInfo(timezone)
        except (zoneinfo.ZoneInfoNotFoundError, ValueError) as e:
            raise ToolError(f"Unknown timezone: {timezone}") from e
    return datetime.datetime.now(tz).isoformat()


MAX_EXPONENT = 10000

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def _safe_pow(base, exp):
    if abs(exp) > MAX_EXPONENT:
        raise ValueError(f"exponent larger than {MAX_EXPONENT}")
    return base**exp


_FUNCTIONS = {
    name: value
    for name, value in vars(math).items()
    if not name.startswith("_") and callable(value)
} | {"abs": abs, "round": round, "min": min, "max": max, "pow": _safe_pow}
_CONSTANTS = {name: getattr(math, name) for name in ("pi", "e", "tau", "inf", "nan")}


def _eval_node(node: ast.AST):
    match node:
        case ast.Expression(body=body):
            return _eval_node(body)
        case ast.Constant(value=value) if isinstance(value, (int, float, complex)) and not isinstance(value, bool):
            return value
        case ast.Name(id=name) if name in _CONSTANTS:
            return _CONSTANTS[name]
        case ast.BinOp(left=left, op=ast.Pow(), right=right):
            return _safe_pow(_eval_node(left), _eval_node(right))
        case ast.BinOp(left=left, op=op, right=right) if type(op) in _BIN_OPS:
            return _BIN_OPS[type(op)](_eval_node(left), _eval_node(right))
        case ast.UnaryOp(op=op, operand=operand) if type(op) in _UNARY_OPS:
            return _UNARY_OPS[type(op)](_eval_node(operand))
        case ast.Call(func=ast.Name(id=name), args=args, keywords=[]) if name in _FUNCTIONS:
            return _FUNCTIONS[name](*(_eval_node(a) for a in args))
    raise ValueError(f"unsupported expression: {ast.unparse(node)}")


@tool(name="calculate", description="Perform mathematical calculations", annotations=LOCAL)
def calculate(
    expression: Annotated[
        str,
        Field(description="Math expression using math module functions (e.g., '2+2', 'sqrt(16)', 'sin(pi/2)')"),
    ],
) -> str:
    try:
        return str(_eval_node(ast.parse(expression, mode="eval")))
    except (SyntaxError, ValueError, TypeError, ArithmeticError) as e:
        raise ToolError(f"Cannot evaluate '{expression}': {e}") from e
