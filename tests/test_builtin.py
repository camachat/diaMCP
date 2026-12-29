import pytest
from mcp.server.mcpserver.exceptions import ToolError

from tools.builtin import calculate, get_time


@pytest.mark.parametrize(
    "expression, expected",
    [("sqrt(16)+2**3", "12.0"), ("-(7 // 2) % 5", "2"), ("max(1, pi)", "3.141592653589793")],
)
def test_calculate_math(expression, expected):
    assert calculate(expression) == expected


@pytest.mark.parametrize(
    "expression",
    [
        "().__class__.__base__.__subclasses__()",
        "__import__('os').system('true')",
        "open('/etc/passwd')",
        "9**9**9**9",
        "pow(10, 10**9)",
        "1/0",
    ],
)
def test_calculate_rejects_unsafe_or_invalid(expression):
    with pytest.raises(ToolError):
        calculate(expression)


def test_get_time_is_timezone_aware():
    assert get_time().endswith("+00:00")


def test_get_time_unknown_timezone():
    with pytest.raises(ToolError):
        get_time("Not/AZone")
