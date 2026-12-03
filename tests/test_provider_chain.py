from __future__ import annotations

import pytest

from voicescope.agent.providers import ModelUnavailable, ProviderChain


class FakeModel:
    def __init__(self, name: str, answer: str, *, fail: bool = False) -> None:
        self.name = name
        self._answer = answer
        self._fail = fail
        self.calls = 0

    def respond(self, request: dict) -> dict:
        self.calls += 1
        if self._fail:
            raise ModelUnavailable(f"{self.name} is down")
        return {"done": self._answer}


def test_chain_uses_the_first_provider() -> None:
    local = FakeModel("local", "from local")
    hosted = FakeModel("hosted", "from hosted")

    chain = ProviderChain([local, hosted])

    assert chain.respond({}) == {"done": "from local"}
    assert (local.calls, hosted.calls) == (1, 0)


def test_chain_falls_back_when_the_first_provider_fails() -> None:
    local = FakeModel("local", "", fail=True)
    hosted = FakeModel("hosted", "from hosted")

    chain = ProviderChain([local, hosted])

    assert chain.respond({}) == {"done": "from hosted"}
    assert (local.calls, hosted.calls) == (1, 1)


def test_chain_reports_which_provider_answered() -> None:
    local = FakeModel("local", "", fail=True)
    hosted = FakeModel("hosted", "from hosted")

    chain = ProviderChain([local, hosted])
    chain.respond({})

    assert chain.last_provider == "hosted"


def test_chain_raises_when_every_provider_fails() -> None:
    chain = ProviderChain([FakeModel("a", "", fail=True), FakeModel("b", "", fail=True)])

    with pytest.raises(ModelUnavailable, match="a is down"):
        chain.respond({})


def test_chain_with_no_providers_is_unavailable() -> None:
    with pytest.raises(ModelUnavailable):
        ProviderChain([]).respond({})
