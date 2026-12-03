from __future__ import annotations

from voicescope.agent import run_agent
from voicescope.control_setup import system_prompt


class RecordingModel:
    def __init__(self) -> None:
        self.requests: list[dict] = []

    def respond(self, request: dict) -> dict:
        self.requests.append(request)
        return {"done": "ok"}


def test_agent_sends_the_system_prompt_with_the_first_request() -> None:
    from voicescope.tools import ToolRegistry

    model = RecordingModel()

    run_agent("mute", ToolRegistry(), model, instructions=system_prompt())

    first_message = model.requests[0]["messages"][0]
    assert first_message == {"role": "system", "content": system_prompt()}
    assert model.requests[0]["messages"][1]["role"] == "user"


def test_system_prompt_is_sent_only_once() -> None:
    from voicescope.tools import ToolRegistry

    class Two:
        def __init__(self) -> None:
            self.requests: list[dict] = []

        def respond(self, request: dict) -> dict:
            self.requests.append(request)
            return {"done": "ok"} if len(self.requests) > 1 else {"tool": "none", "arguments": {}}

    model = Two()

    run_agent("mute", ToolRegistry(), model, instructions=system_prompt())

    system_count = sum(
        1 for message in model.requests[-1]["messages"] if message.get("role") == "system"
    )
    assert system_count == 1
