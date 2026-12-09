"""Model providers.

One class for any endpoint that speaks the OpenAI chat-completions format
with tool calling. This covers most hosted providers and local runtimes such
as Ollama's OpenAI-compatible endpoint.
"""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

Post = Callable[[dict[str, Any]], dict[str, Any]]


class ModelUnavailable(RuntimeError):
    """The model endpoint could not be reached or returned an error."""


def first_tool_call(payload: dict[str, Any]) -> dict[str, Any] | None:
    """Return the first requested tool call, or ``None`` when the model is done."""
    choices = payload.get("choices") or []
    if not choices:
        return None
    message = choices[0].get("message") or {}
    calls = message.get("tool_calls") or []
    return calls[0] if calls else None


class OpenAICompatibleModel:
    """Talks to a chat-completions endpoint and returns a uniform response."""

    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        api_key: str | None = None,
        timeout: float = 60.0,
        post: Post | None = None,
    ) -> None:
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._model = model
        self._api_key = api_key
        self._timeout = timeout
        self._post = post or self._post_http
        self.name = model

    def respond(self, request: dict[str, Any]) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self._model,
            "stream": False,
            "messages": request["messages"],
        }
        if request.get("tools"):
            payload["tools"] = request["tools"]
        payload["messages"] = self.prepare_messages(request["messages"])
        data = self._post(payload)
        call = first_tool_call(data)
        if call is None:
            content = _content(data)
            return {"done": content}
        function = call.get("function") or {}
        return {
            "tool": function.get("name", ""),
            "arguments": _arguments(function.get("arguments")),
            "call_id": call.get("id", ""),
        }

    @staticmethod
    def tool_message(response: dict[str, Any], content: str) -> dict[str, str]:
        """Build the message that returns a tool result to the model."""
        return {"role": "tool", "tool_call_id": response.get("call_id", ""), "content": content}

    @staticmethod
    def assistant_message(response: dict[str, Any]) -> dict[str, Any]:
        """Build the assistant message that announced a tool call.

        OpenAI-compatible APIs require this message before the matching
        ``tool`` result. Without it the next request is rejected.
        """
        call_id = response.get("call_id") or "call_0"
        return {
            "role": "assistant",
            "content": None,
            "tool_calls": [{
                "id": call_id,
                "type": "function",
                "function": {
                    "name": response.get("tool", ""),
                    "arguments": json.dumps(response.get("arguments") or {}),
                },
            }],
        }

    @staticmethod
    def prepare_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Turn a tool result that points to an image into an image message.

        Most endpoints do not accept images inside a ``tool`` message, so a
        result whose text is a path to a PNG file is sent as a ``user`` message
        that carries the image. Everything else is sent unchanged.
        """
        prepared: list[dict[str, Any]] = []
        for message in messages:
            content = message.get("content")
            if message.get("role") != "tool" or not isinstance(content, str):
                prepared.append(message)
                continue
            path_text = content.removeprefix("ok: ").strip()
            path = Path(path_text)
            if not path_text.lower().endswith(".png") or not path.is_file():
                prepared.append(message)
                continue
            encoded = base64.b64encode(path.read_bytes()).decode("ascii")
            prepared.append({
                "role": "user",
                "content": [
                    {"type": "text", "text": "Result of the last tool call (screenshot):"},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{encoded}"}},
                ],
            })
        return prepared

    def _post_http(self, payload: dict[str, Any]) -> dict[str, Any]:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(self._url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise ModelUnavailable(str(exc)) from exc


def _content(payload: dict[str, Any]) -> str:
    choices = payload.get("choices") or []
    if not choices:
        return ""
    return str((choices[0].get("message") or {}).get("content") or "").strip()


def _arguments(raw: Any) -> dict[str, Any]:
    """Parse the arguments string. Malformed arguments become an empty dict."""
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


class ProviderChain:
    """Try providers in order and use the first one that answers."""

    def __init__(self, providers: list[Any]) -> None:
        if not providers:
            raise ModelUnavailable("No model provider is configured.")
        self._providers = providers
        self.last_provider: str | None = None

    def respond(self, request: dict[str, Any]) -> dict[str, Any]:
        first_error: Exception | None = None
        for provider in self._providers:
            try:
                response = provider.respond(request)
            except ModelUnavailable as exc:
                first_error = first_error or exc
                continue
            self.last_provider = getattr(provider, "name", provider.__class__.__name__)
            return response
        raise first_error or ModelUnavailable("No model provider is configured.")

    @staticmethod
    def tool_message(response: dict[str, Any], content: str) -> dict[str, str]:
        return {"role": "tool", "tool_call_id": response.get("call_id", ""), "content": content}

    @staticmethod
    def assistant_message(response: dict[str, Any]) -> dict[str, Any]:
        return OpenAICompatibleModel.assistant_message(response)
