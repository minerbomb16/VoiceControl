# VoiceControl

Local speech-to-text with speaker filtering and voice control of Windows.

Speak a command. The transcript is either handled by a fast built-in command
router or by a tool-calling agent that can use the Windows desktop.

## Install and run

Requirements: Windows 10/11, Python 3.11+, [uv](https://docs.astral.sh/uv/),
a microphone.

```powershell
uv sync
uv run voicescope
```

`uv sync` installs the Windows control packages (`pywinauto`, `pycaw`, `mss`,
`Pillow`) automatically.

On Linux (audio + UI only, desktop actions are Windows-only):

```sh
sudo apt install libportaudio2 libxcb-cursor0 libxkbcommon-x11-0
./run.sh
```

## First run

1. Open **My voice** and record a 6-second voice profile. The profile is stored
   as a 256D embedding; the audio is discarded.
2. Open **Live test** and click **▶ Start listening** (`Ctrl+R`).
3. Speak in English. Live text appears; completed phrases turn green and clear.
4. If **Voice control** is enabled, the final text is executed as a command.

## Ollama model storage

Ollama models are stored in **`D:\ollamaModels`**, outside the system/user
profile. This is configured in two places because current Ollama desktop
versions read both:

- the user environment variable `OLLAMA_MODELS=D:\ollamaModels`,
- the Ollama desktop setting `settings.models` in
  `%LOCALAPPDATA%\Ollama\db.sqlite`.

Both values are set on this machine. Existing models were migrated from
`%USERPROFILE%\.ollama\models`; the old copy has been removed.

Only Ollama models live in `D:\ollamaModels`. VoiceScope's own speech models
(Silero VAD, WeSpeaker and Whisper) remain in `%APPDATA%\VoiceScope\models`,
because they are local runtime assets rather than Ollama models.

If Ollama is reinstalled, check **Ollama → Settings → Models directory** and set
it to `D:\ollamaModels`, then restart Ollama. From PowerShell, the environment
variable can be set persistently with:

```powershell
[Environment]::SetEnvironmentVariable("OLLAMA_MODELS", "D:\ollamaModels", "User")
```

## Speech recognition accuracy

The default final model is **`small.en`** (English-only, ~460 MB). It is more
accurate than `base` on short commands and it no longer produces the transient
“7” that a 0.7-second partial preview with `base` sometimes showed. The default
beam size is 5, and a small command vocabulary (`set volume`, `mute`, `open`,
`close`, app names) is passed as Whisper hotwords.

Other choices in Settings → Transcription:

- `base.en` — fastest English-only option, less accurate;
- `small.en` — recommended balance;
- `medium.en` / `distil-large-v3` / `large-v3-turbo` — more accurate but slower
  on CPU and use more memory;
- `small`, `base`, `medium`, `large-v3` — multilingual models. Models ending in
  `.en` force English recognition.

Live preview is updated from short partial audio, while the final command uses
the complete phrase and a larger beam. The final text is what the command layer
uses, so a temporary partial can differ from the executed command.

## Voice control

Voice control is enabled by default and its status is shown on the dashboard.
Built-in commands work without a language model:

| Say | Action |
| --- | --- |
| “mute” / “unmute” | toggle system mute |
| “volume 40 percent” | set master volume |
| “list windows” | list visible windows |
| “take a screenshot” | save a screenshot to the data folder |
| “minimize Notepad window” | minimize a window by title |
| “focus Notepad window” | bring a window to the front |
| “next window” | Alt+Tab |
| “show desktop” | minimize everything (Win+D) |

Opening applications and free-form requests go through the agent. The app
catalog is built dynamically from the Start Menu, UWP/Store applications and
the Windows App Paths registry, so newly installed programs are found without
changing code. The `launch` tool searches this live catalog itself and tolerates
approximate or mistranscribed names; if the app is already running, its existing
window is focused instead of opening a duplicate. `find_apps` is available for
listing the installed names when a launch finds no match. The catalog is cached
for two minutes and refreshes automatically when a search finds nothing.
Repeated identical agent tool calls are ignored, so a small model cannot launch
the same app twice in one request.

The agent can also close applications: say “close calculator”, “close notepad”
or “close Chrome”. It matches running windows and process names, so it works
with both classic and Store applications. Closing is guarded: it requires an
explicit close request and the named application; the agent cannot close extra
apps, and only one app/window may be closed per request.

While a command is running, the dashboard shows a rotating spinner and
“Processing command…”, and the overlay shows “Executing command…”. The result is
then displayed in green (success) or red (failure) and written to the event log
and `actions.jsonl`.

Free-form requests (e.g. “open the budget spreadsheet and increase groceries by
50 dollars”) need an LLM. Configure one in **Settings → Voice control**:

### Local model (recommended for privacy)

1. Install [Ollama](https://ollama.com/) and pull a tool-calling model, e.g.
   `ollama pull llama3.2`.
2. In Settings set:
   - **Local model URL**: `http://localhost:11434/v1`
   - **Local model name**: `llama3.2`
3. Leave the hosted fields empty. Save settings.

The app tries the local provider first.

### Hosted model

1. Set a hosted OpenAI-compatible endpoint and model name in Settings.
2. Put the key in the environment **before starting the app**:

   ```powershell
   $env:VOICESCOPE_API_KEY = "your-key"
   uv run voicescope
   ```

   The key is never written to `config.json`. The Settings card shows whether
   the environment variable is present.

### Status and testing

- Dashboard chip and **Settings → Voice control** show:
  - `commands only` when no model is configured,
  - `ready` when a model is configured,
  - `error` when the Windows packages or configuration are wrong.
- **Test backend (list windows)** runs a safe read-only command through the
  same worker that receives transcripts. Its result appears in the event log.
- **Test agent (model)** sends a free-form request to the model; use it after
  configuring Ollama or a hosted model.
- Every executed action is appended to `%APPDATA%\VoiceScope\actions.jsonl`.
- `Ctrl+Shift+Esc` in the app stops the agent before its next action.

If nothing happens after speaking:

1. Check the **Voice control** status on the dashboard.
2. Make sure transcription is enabled and text appears in the live text card.
3. For free-form requests, verify a model is configured and reachable.
4. Run **Test control (list windows)** and read the event log or
   `actions.jsonl`.

## Safety

Voice control executes actions without a per-action confirmation. The voice
filter is a second gate; keep it enabled if other people may speak near the
computer. The agent is limited to the allowlisted tools, every action is
logged, and the abort shortcut is available. Screen content is treated as
untrusted input in the agent prompt.

The app does not store audio recordings. Only the voice-profile embedding is
written to disk.

## Tests

```powershell
uv run pytest
```

The suite covers the command router, agent loop, providers, tool registry,
action log, configuration, VAD and speaker profile. Windows desktop actions are
checked with:

```powershell
.venv\Scripts\python scripts\check_windows.py
```

This script changes the volume and opens Notepad, so run it only when that is
acceptable.
