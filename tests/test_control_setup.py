from __future__ import annotations

import logging

from voicescope.agent.providers import ModelUnavailable, OpenAICompatibleModel, ProviderChain
from voicescope.control_setup import build_model, system_prompt


def test_local_model_is_first_and_hosted_is_the_fallback() -> None:
    providers = build_model(
        local_url="http://localhost:11434/v1", local_model="local-vision",
        hosted_url="https://openrouter.ai/api/v1", hosted_model="vendor/model", api_key="secret-key",
    )

    assert isinstance(providers, ProviderChain)
    names = [provider.name for provider in providers._providers]
    assert names == ["local-vision", "vendor/model"]


def test_hosted_model_is_skipped_when_no_name_is_set() -> None:
    providers = build_model(
        local_url="http://localhost:11434/v1", local_model="local-vision",
        hosted_url="https://example.invalid/v1", hosted_model="", api_key="",
    )

    names = [provider.name for provider in providers._providers]
    assert names == ["local-vision"]


def test_local_model_is_skipped_when_no_name_is_set() -> None:
    providers = build_model(
        local_url="http://localhost:11434/v1", local_model="",
        hosted_url="https://example.invalid/v1", hosted_model="vendor/model", api_key="k",
    )

    names = [provider.name for provider in providers._providers]
    assert names == ["vendor/model"]


def test_no_model_at_all_raises_a_clear_error() -> None:
    try:
        build_model(
            local_url="http://localhost:11434/v1", local_model="",
            hosted_url="https://example.invalid/v1", hosted_model="", api_key="",
        )
    except ModelUnavailable as exc:
        assert "No model" in str(exc)
    else:
        raise AssertionError("expected ModelUnavailable")


def test_api_key_is_sent_only_to_the_hosted_endpoint() -> None:
    sent: list[str | None] = []

    class Server:
        def __init__(self, url: str) -> None:
            self.url = url

        def __call__(self, payload: dict) -> dict:
            sent.append(self.url)
            return {"choices": [{"message": {"content": "ok"}}]}

    hosted = OpenAICompatibleModel("https://example.invalid/v1", "vendor/model",
                                   api_key="secret-key", post=Server("hosted"))
    local = OpenAICompatibleModel("http://localhost:11434/v1", "local-vision", post=Server("local"))

    hosted.respond({"messages": [], "tools": []})
    local.respond({"messages": [], "tools": []})

    assert sent == ["hosted", "local"]
    assert hosted._api_key == "secret-key"
    assert local._api_key is None


def test_system_prompt_tells_the_model_what_it_may_do() -> None:
    prompt = system_prompt()

    assert "tools" in prompt.lower()
    assert "user" in prompt.lower()


def test_build_model_never_logs_the_api_key(caplog) -> None:
    with caplog.at_level(logging.DEBUG):
        build_model(
            local_url="http://localhost:11434/v1", local_model="",
            hosted_url="https://example.invalid/v1", hosted_model="vendor/model", api_key="secret-key",
        )

    assert "secret-key" not in caplog.text
