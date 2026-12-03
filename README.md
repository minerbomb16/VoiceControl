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

## Voice control (Windows)

The app can turn what it says into actions on the computer. This is off by
default. It needs Windows.

### Install the desktop libraries

From the project directory:

```powershell
uv sync --extra control
```

### Check the desktop actions

Run this once, with the app closed:

```powershell
.venv\Scripts\python scripts\check_windows.py
```

It prints `OK` or `FAIL` for each action. It sets the volume to 30 percent,
opens Notepad, types text into it, takes a screenshot and closes it.

### Choose a model

Spoken text is handled in two ways.

- **Commands** such as `mute`, `volume 40 percent` or `open notepad` are
  matched by text. They need no model and work offline.
- **Anything else** goes to a model that supports tool calling. The model
  chooses an action and the app performs it. At most 15 actions are performed
  per request.

The model can run on your computer or in the cloud. You need at least one.

| Where | What you need | Settings |
|---|---|---|
| On your computer | A local model server, for example [Ollama](https://ollama.com) | `local_url`, `local_model` |
| In the cloud | Any provider with an OpenAI-compatible API, for example [OpenRouter](https://openrouter.ai) | `hosted_url`, `hosted_model`, and the `VOICESCOPE_API_KEY` environment variable |

When both are set, the local model is used first. If it does not answer, the
request goes to the cloud model.

The model must support both tool calling and images if it is to read
screenshots. Some vision models do not support tools. In Ollama, check a model
with `ollama show <model>` and look for `tools` in the capabilities.

### Turn it on

Open the configuration file. On Windows it is
`%APPDATA%\VoiceScope\config.json`. Add a `control` section:

```json
"control": {
  "enabled": true,
  "local_url": "http://localhost:11434/v1",
  "local_model": "qwen3-vl:8b",
  "hosted_url": "https://openrouter.ai/api/v1",
  "hosted_model": "",
  "max_steps": 15
}
```

Leave `local_model` or `hosted_model` empty to leave that model out.

### Use it

Start the app as usual and begin listening. What you say is transcribed and
then run, without a confirmation step.

| You say | What happens |
|---|---|
| `mute` | The sound is muted. |
| `unmute` | The sound is unmuted. |
| `volume 40 percent` | The volume is set to 40 percent. |
| `open notepad` | Notepad is started. |
| Anything else | The model decides which actions to take. |

Press `Ctrl+Shift+Esc` in the app window to stop the model before its next
action. This works only while the app window is in focus.

Every action is written to `actions.jsonl` in the app data folder. Text that
was typed is not stored.

### Limitations

- Any sentence that starts with `open` starts a program. It is not passed to
  the model.
- The speaker filter is off by default. Any speech that the microphone picks
  up can be run. Enabling the filter limits commands to one voice.
- Screenshots leave the computer when a cloud model is used.
- The desktop actions have not been tested on Windows yet. Please run
  `scripts\check_windows.py` and report any `FAIL` lines.

More detail is in `research_control.md`, section 13.
