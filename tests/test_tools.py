from __future__ import annotations

import pytest

from voicescope.tools import ToolError, ToolRegistry, tool


def test_tool_records_name_description_and_schema() -> None:
    @tool(description="Set the master volume.")
    def set_volume(level: int) -> str:
        return f"volume {level}"

    assert set_volume.name == "set_volume"
    assert set_volume.description == "Set the master volume."
    assert set_volume.parameters["type"] == "object"
    assert set_volume.parameters["required"] == ["level"]
    assert set_volume.parameters["properties"]["level"]["type"] == "integer"
    assert set_volume("40") == "volume 40"


def test_registry_lists_tools_in_definition_order() -> None:
    registry = ToolRegistry()

    @registry.register(description="Second.")
    def second_tool() -> None:
        return None

    @registry.register(description="First.")
    def first_tool() -> None:
        return None

    assert [item.name for item in registry] == ["second_tool", "first_tool"]


def test_registry_schemas_are_sent_to_the_model() -> None:
    registry = ToolRegistry()

    @registry.register(description="Set the master volume.")
    def set_volume(level: int) -> None:
        return None

    assert registry.schemas() == [
        {
            "type": "function",
            "function": {
                "name": "set_volume",
                "description": "Set the master volume.",
                "parameters": {
                    "type": "object",
                    "required": ["level"],
                    "properties": {"level": {"type": "integer"}},
                },
            },
        }
    ]


def test_registry_rejects_a_duplicate_tool_name() -> None:
    registry = ToolRegistry()

    @registry.register(description="One.")
    def launch(name: str) -> None:
        return None

    with pytest.raises(ToolError, match="already registered"):

        @registry.register(description="Two.")
        def launch(path: str) -> None:  # noqa: F811
            return None


def test_registry_call_rejects_an_unknown_tool() -> None:
    with pytest.raises(ToolError, match="Unknown tool"):
        ToolRegistry().call("no_such_tool", {})


def test_registry_call_coerces_json_arguments() -> None:
    registry = ToolRegistry()

    @registry.register(description="Set the master volume.")
    def set_volume(level: int) -> int:
        return level

    @registry.register(description="Press keys.")
    def press_keys(keys: list[str]) -> str:
        return "+".join(keys)

    assert registry.call("set_volume", {"level": "40"}) == 40
    assert registry.call("press_keys", {"keys": "[\"ctrl\", \"s\"]"}) == "ctrl+s"
    schema = registry.schemas()[1]["function"]["parameters"]["properties"]["keys"]
    assert schema == {"type": "array", "items": {"type": "string"}}


def test_registry_call_reports_a_failed_tool() -> None:
    registry = ToolRegistry()

    @registry.register(description="Always fails.")
    def broken() -> None:
        raise RuntimeError("device missing")

    with pytest.raises(ToolError, match="device missing"):
        registry.call("broken", {})
