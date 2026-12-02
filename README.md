# VoiceControl
Application for system voice control

## Linux

VoiceScope requires Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).
On Debian or Ubuntu, install the audio and Qt runtime libraries before running:

```sh
sudo apt install libportaudio2 libxcb-cursor0 libxkbcommon-x11-0
```

From the project directory, start the app with:

```sh
./run.sh
```

The script runs `uv run voicescope`, which installs the locked Python
dependencies on first use. Your desktop session must provide a working
microphone through ALSA, PulseAudio, or PipeWire. On other distributions,
install the equivalent PortAudio and Qt/XCB runtime packages with that
distribution's package manager.
