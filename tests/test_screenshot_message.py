from __future__ import annotations

import base64
from pathlib import Path

from voicescope.agent.providers import OpenAICompatibleModel


class FakeServer:
    def __init__(self, responses: list[dict]) -> None:
        self._responses = list(responses)
        self.requests: list[dict] = []

    def __call__(self, payload: dict) -> dict:
        self.requests.append(payload)
        return self._responses.pop(0)


def test_screenshot_result_is_sent_to_the_model_as_an_image(tmp_path: Path) -> None:
    server = FakeServer([{"choices": [{"message": {"content": "I see Notepad."}}]}])
    model = OpenAICompatibleModel("http://localhost:11434/v1", "vision", post=server)
    image_path = tmp_path / "shot.png"
    image_path.write_bytes(b"\x89PNG\r\n\x1a\nfake")

    message = model.tool_message({"call_id": "call_1"}, f"ok: {image_path}")

    rebuilt = model.prepare_messages([{"role": "user", "content": "look"}, message])
    image_message = rebuilt[-1]
    assert image_message["role"] == "user"
    url = image_message["content"][1]["image_url"]["url"]
    assert url.startswith("data:image/png;base64,")
    assert base64.b64decode(url.split(",", 1)[1]) == b"\x89PNG\r\n\x1a\nfake"


def test_text_results_are_sent_as_text(tmp_path: Path) -> None:
    model = OpenAICompatibleModel("http://localhost:11434/v1", "vision", post=FakeServer([]))

    rebuilt = model.prepare_messages([{"role": "user", "content": "mute"}, {"role": "tool", "content": "ok: muted"}])

    assert rebuilt[-1] == {"role": "tool", "content": "ok: muted"}
