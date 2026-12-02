"""Enumeration helpers for audio devices."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class InputDevice:
    index: int
    name: str
    host_api: str
    channels: int
    default_rate: int

    @property
    def label(self) -> str:
        return f"{self.name}  ·  {self.host_api} · {self.channels} in"


def list_input_devices() -> list[InputDevice]:
    try:
        import sounddevice as sd

        devices = sd.query_devices()
        apis = sd.query_hostapis()
    except Exception:
        return []
    result: list[InputDevice] = []
    for index, info in enumerate(devices):
        if info.get("max_input_channels", 0) <= 0:
            continue
        api_index = int(info.get("hostapi", -1))
        api_name = apis[api_index]["name"] if 0 <= api_index < len(apis) else "?"
        result.append(
            InputDevice(
                index=index,
                name=str(info.get("name", "Mikrofon")),
                host_api=str(api_name),
                channels=int(info.get("max_input_channels", 1)),
                default_rate=int(info.get("default_samplerate") or 48_000),
            )
        )
    return result


def default_input_label() -> str:
    try:
        import sounddevice as sd

        index = sd.default.device[0]
        if index is not None and index >= 0:
            info = sd.query_devices(index)
            return f"System default — {info['name']}"
    except Exception:
        pass
    return "Default system device"
