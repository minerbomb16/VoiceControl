"""Tool registry: Python functions exposed to the command layer and the agent."""

from __future__ import annotations

import inspect
import json
from dataclasses import dataclass
from typing import Any, Callable, get_type_hints


class ToolError(RuntimeError):
    """A tool call could not be carried out."""


_TYPES = {int: "integer", float: "number", str: "string", bool: "boolean"}


def _argument_type(annotation: Any) -> str:
    origin = getattr(annotation, "__origin__", None)
    if origin is not None and annotation is not str:
        return "string"
    return _TYPES.get(annotation, "string")


def _argument_schema(annotation: Any) -> dict[str, Any]:
    """Describe a tool argument for the JSON schema sent to the model."""
    origin = getattr(annotation, "__origin__", None)
    if origin in (list, tuple):
        args = getattr(annotation, "__args__", ())
        item = args[0] if args else str
        return {"type": "array", "items": {"type": _argument_type(item)}}
    return {"type": _argument_type(annotation)}


def _required(argument: inspect.Parameter) -> bool:
    return argument.default is inspect.Parameter.empty


@dataclass(frozen=True)
class Tool:
    """One action the computer can perform."""

    name: str
    description: str
    parameters: dict[str, Any]
    func: Callable[..., Any]

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        return self.func(*args, **kwargs)


def tool(*, description: str) -> Callable[[Callable[..., Any]], Tool]:
    """Turn a plain function into a :class:`Tool` with a JSON schema."""

    def decorate(func: Callable[..., Any]) -> Tool:
        return Tool(
            name=func.__name__,
            description=description,
            parameters=_schema(func),
            func=func,
        )

    return decorate


def _schema(func: Callable[..., Any]) -> dict[str, Any]:
    hints = get_type_hints(func)
    properties: dict[str, Any] = {}
    required: list[str] = []
    for name, parameter in inspect.signature(func).parameters.items():
        if parameter.kind in (
            inspect.Parameter.VAR_POSITIONAL,
            inspect.Parameter.VAR_KEYWORD,
        ):
            continue
        annotation = hints.get(name, str)
        properties[name] = _argument_schema(annotation)
        if _required(parameter):
            required.append(name)
    return {"type": "object", "required": required, "properties": properties}


class ToolRegistry:
    """Ordered collection of tools with schemas for the model."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, *, description: str) -> Callable[[Callable[..., Any]], Tool]:
        def decorate(func: Callable[..., Any]) -> Tool:
            item = tool(description=description)(func)
            if item.name in self._tools:
                raise ToolError(f"Tool '{item.name}' is already registered.")
            self._tools[item.name] = item
            return item

        return decorate

    def __iter__(self):
        return iter(self._tools.values())

    def __len__(self) -> int:
        return len(self._tools)

    def __contains__(self, name: object) -> bool:
        return name in self._tools

    def schemas(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": item.name,
                    "description": item.description,
                    "parameters": item.parameters,
                },
            }
            for item in self
        ]

    def call(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        if name not in self._tools:
            raise ToolError(f"Unknown tool '{name}'.")
        item = self._tools[name]
        coerced = {
            key: _coerce(value, item.parameters["properties"].get(key, {}))
            for key, value in (arguments or {}).items()
        }
        try:
            return item(**coerced)
        except ToolError:
            raise
        except Exception as exc:
            raise ToolError(str(exc)) from exc


def _coerce(value: Any, spec: dict[str, Any]) -> Any:
    """Convert a JSON argument to the type the tool function expects."""
    expected = spec.get("type")
    if expected == "integer":
        return int(value)
    if expected == "number":
        return float(value)
    if expected == "boolean" and isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes"}
    if expected == "array" and isinstance(value, str):
        try:
            parsed = json.loads(value)
        except ValueError:
            return value
        return parsed if isinstance(parsed, list) else value
    return value
