# VoiceControl: turning voice commands into computer actions

Research report for the VoiceScope app in `minerbomb16/VoiceControl`.
Date: 2026-12-03. Author: AI assistant (Hermes Agent), prepared for the project team.

**Purpose.** The app already turns speech into text. This report examines how to
turn that text into actions on the computer, and what an agent adds. It ends
with five implementation options and one recommendation. No code was changed.

## 1. Summary

- **The app stops one step too early.** It detects speech, filters by speaker and
  transcribes, then discards the text. A function named `_handoff_text` is the
  documented place to connect the next stage.
- **A general agent is not the right first step.** On long, cross-application
  tasks, the best agents complete under half of them. For short spoken commands
  a fixed command layer is faster, cheaper and more predictable.
- **Recommendation.** Build a fixed command layer first, with an agent as a
  fallback for everything the commands do not cover. Execute actions through
  the operating system's accessibility interface and fall back to coordinates
  only when that interface is unavailable.
- **Safety is part of the design, not an add-on.** The agent reads the screen,
  and anything on the screen can try to instruct it. Actions with lasting
  effects need a confirmation step and a way to abort.

## 2. What the repository has today

| Area | State | Where |
|---|---|---|
| Microphone capture | Done | `audio/engine.py` |
| Speech detection (Silero VAD, energy fallback) | Done | `audio/vad.py`, `audio/segmenter.py` |
| Speaker filter (optional) | Done | `audio/speaker.py` |
| Transcription (faster-whisper, local) | Done | `audio/transcription.py` |
| Overlay and dashboard | Done | `ui/overlay.py`, `ui/dashboard_page.py` |
| Command interpretation | Missing | — |
| Action execution | Missing | — |
| Agent loop | Missing | — |

Facts that matter for the design:

- **Handoff point.** `MainWindow._on_final_text` in `ui/main_window.py` receives
  the final transcript and calls `_handoff_text(text, segment)`, which only
  writes a log line. The docstring calls it an "extension point for downstream
  processing".
- **Handoff happens before the text is shown.** `_handoff_text` runs before
  `_present_final`, so an action can start before the user has read the
  transcript. The `instruction.txt` file describes a different order: show the
  transcript, then execute, and let the user say "Cancel".
- **No wake word.** Every utterance that passes the voice filter is
  transcribed. Without the filter, any speech in the room becomes a command.
- **Threading.** Audio and transcription already run in `QThread` workers. The
  agent needs the same pattern, because it blocks for seconds at a time.
- **Tests.** 20 unit tests cover configuration, audio processing and the
  speaker profile. Nothing covers interpretation or actions.
- **Languages.** Whisper supports English, Polish, German and automatic
  detection. The default is English.
- **Abort.** `Escape` hides the overlay. It does not stop anything.
- **Platform.** Windows and Linux. `README.md` refers to `run.sh`, which is not
  in the repository.
- **Repository state.** Three commits, no licence file, and the signed-in
  GitHub account has read-only access.

## 3. The pipeline

```
microphone → VAD → speaker filter → Whisper → transcript
                                                  │
        ┌─────────────────────────────────────────┘
        ▼
   router ──► command layer ──► action ──► result ──► overlay
        │
        └──────► agent loop ──► tools ──► observe ──┘
```

The three new parts are:

1. **Router.** Decides whether the transcript is a known command or needs the
   agent.
2. **Command layer.** A fixed list of actions with a grammar. Fast and
   deterministic.
3. **Agent.** A model that can look at the screen, choose tools and repeat
   until the task is done. Slow, flexible and less predictable.

## 4. What an agent is good at, and what it is not

Numbers from public benchmarks show where each approach fits. They come from
different benchmarks and should be read as orders of magnitude, not as a
prediction for this project.

| Setting | Result | Source |
|---|---|---|
| Short tasks, mostly one application (OSWorld-Verified) | Top agents 83–90%, human baseline 72% | Presenc.ai leaderboard summary, Oct 2026 |
| Long workflows, several applications (OSWorld 2.0) | 20.6% at release; 44.3% best binary completion later | Snorkel AI, Sep 2026 |
| Average tool calls per long task | About 318 | Snorkel AI, Sep 2026 |
| Median human time per long task | About 1.6 hours | Snorkel AI, Sep 2026 |

What this means for a voice assistant:

- **Agents fail on long tasks, not on clicking.** The OSWorld 2 analysis lists
  the causes: losing track of constraints, missing information that arrives
  mid-task, guessing instead of asking, and skipping verification. A spoken
  command that needs 300 steps is not a good use case.
- **Short commands are easy for an agent and cheaper without one.** "Mute the
  sound", "next window" and "take a screenshot" do not need a model that
  reasons over screenshots.
- **Vision models are less reliable than a direct interface.** Anthropic's
  documentation lists computer vision accuracy, tool selection accuracy and
  latency as known limitations. The same documentation recommends asking a
  human before consequential actions.
- **Latency is visible to the user.** Anthropic states that computer-use
  latency can be too slow for human-directed interaction. A voice command that
  takes ten seconds feels broken.

## 5. Options for interpreting a command

### 5.1 Fixed grammar (no model)

A list of phrases mapped to actions, matched by exact text, regular
expressions or a parser library.

- **Latency:** effectively zero. A 2026 study of an offline dictation tool
  (YazSes) reports a command grammar taking 0.021 ms per call.
- **Reliability:** the output is the same for the same input. Errors come only
  from the transcript. YazSes reports 100% action accuracy on its command
  fixtures and a 0.0% false-positive rate on ordinary prose. The authors note
  that these figures assume a correct transcript.
- **Cost:** none. Works offline.
- **Limit:** every phrasing must be written in advance. The user has to learn
  the command words.
- **Relevant experience:** users of voice coding tools such as Talon report
  that short, distinct command words work better than long descriptive
  phrases, and that the main difficulty is picking words the recognizer does
  not confuse.

### 5.2 Intent classifier plus slots (small model)

A small model maps a sentence to an intent and a set of parameters, for example
intent `set_volume` with `level=40`.

- **Latency:** low. One benchmark of a home-assistant router measured an
  embedding classifier at about 10 ms and small language models at 77–153 ms.
- **Accuracy:** the same benchmark reached 97% with an embedding classifier on
  68 phrases. Models below about 1.5 GB misrouted a noticeable share of
  general questions.
- **Cost:** low. Can run on the CPU.
- **Limit:** needs a labelled set of example phrases, and it only covers the
  intents it was trained on. It cannot decide that no intent applies. A 2026
  study of on-device routing found this "abstention" decision to be the part
  that needs a neural component.
- **Fit:** a good middle layer when the command list grows to dozens of
  commands with parameters.

### 5.3 Language model with tool calling (the agent)

A model receives the transcript, a description of available tools and,
optionally, a screenshot. It returns a tool call. The app executes it and
returns the result. This repeats until the model reports that the task is done.

- **Latency:** seconds per step. A home-automation benchmark measured about
  2.7 s for one tool round on a local 4 B model, and several seconds with a
  hosted model.
- **Flexibility:** handles phrasing nobody wrote down, and multi-step tasks.
- **Cost:** each step sends a screenshot or text to the model.
- **Limit:** less predictable. The model can choose the wrong tool or the
  wrong arguments, and it can be misled by what is on the screen.

### 5.4 Hybrid router (recommended)

A fast first stage handles known commands. Anything else goes to the agent.

- The router can be exact matching first, then an embedding classifier, then
  the agent.
- **Benefits:** known commands stay fast and free. New or complex requests
  still work.
- **Cost:** two paths to maintain and to test.

## 6. Options for acting on the computer

### 6.1 Screenshot and coordinates (vision)

The model looks at a picture of the screen and returns pixel coordinates for
clicks and typed text.

- **Works everywhere**, including applications that draw their own interface,
  remote desktops and games.
- **Fragile.** Clicks depend on resolution, window position and display
  scaling. Anthropic's guidance calls downscaling screenshots before sending
  "the single highest impact optimization", because coordinate mismatches are
  "the primary cause of click inaccuracy at high resolutions".
- **Slow and expensive.** Each step sends an image.
- **Privacy.** Screenshots can contain passwords, messages and documents.

### 6.2 Accessibility tree (recommended where available)

The operating system exposes every user interface element as a tree of named
controls with properties and supported actions. Windows provides UI
Automation; Linux desktops commonly use AT-SPI.

- **Stable.** Actions address a control by name, type or automation identifier.
  A guide to Windows interface automation describes coordinate clicks as
  breaking "the moment window position, resolution, DPI scaling, theme, or
  font settings change".
- **Verifiable.** The app can read back the state of a control, so it knows
  whether an action worked.
- **Fast and cheap.** Text only, no image processing.
- **Limits:**
  - Applications that render their own graphics may expose nothing.
  - Windows blocks input from a lower-privilege process to one running as
    administrator.
  - Many applications expose a partial or poorly labelled tree, or none at
    all. How much an application exposes depends on its UI toolkit and must be
    tested per application. Applications that draw their own graphics, and
    some Chromium-based applications, are the usual problem cases.
- **Libraries:** `pywinauto` and `uiautomation` for Windows, `pyatspi` or
  `atomac` equivalents for other platforms.

### 6.3 Direct interfaces

Where an application has a command line, a scripting interface or an HTTP API,
calling it directly is more reliable than either of the above.

- **Examples:** launching a program, changing system volume, taking a
  screenshot, running a shell command, controlling a media player.
- **Limits:** only for actions someone has prepared in advance.

### 6.4 Recommended combination

```
1. Direct interface, if one exists for the action
2. Otherwise accessibility tree
3. Otherwise screenshot and coordinates
```

Log which path each action took. Over time this shows where coordinates are
needed and whether better support can be added.

## 7. Safety and security

An agent that acts on a desktop has a larger attack surface than a chat
assistant, because it treats what is on the screen as input.

- **Indirect prompt injection is a real risk.** A 2026 Cloud Security Alliance
  research note documents real incidents and lists hidden techniques such as
  invisible Unicode characters, zero-size fonts and white-on-white text. A
  large public red-teaming competition found every tested model vulnerable,
  with attack success rates from 0.5% to 8.5%.
- **Low-harm injections are harder to catch.** A 2026 paper describes injected
  goals such as starring a repository that look like ordinary task steps, and
  so pass both model safeguards and human review.
- **Standard measures**, following Anthropic's documentation and SDK guidance:
  - Confirm before actions with lasting effects: sending messages, deleting
    files, payments, installing software, entering credentials.
  - Keep a global abort key that cannot be overridden by page content.
  - Limit which tools exist. If a task needs no shell access, do not provide it.
  - Log every action with a screenshot or an accessibility snapshot.
  - Treat screen content, window titles and clipboard text as untrusted.
  - On Linux, the voice filter is a second gate. Without it, anyone in the room
    can issue commands.
- **Specific to this app:** the voice filter is off by default. Enabling
  actions without it means any speech becomes a command.

## 8. Options considered for the agent implementation

Each option is a complete design. "Effort" is an estimate of working time for
one developer familiar with the code.

### Option A: fixed commands only

A grammar of 20–40 commands that call direct interfaces.

- **Scope:** volume, media, windows, launching applications, screenshots.
- **Effort:** about 3–5 days.
- **Pros:** fast, deterministic, works offline, no model cost, easy to test.
- **Cons:** limited to prepared actions. No multi-step tasks.

### Option B: commands plus a hosted general model

Known commands run locally. Everything else goes to a hosted model with tool
calling and screenshots.

- **Effort:** about 1–2 weeks.
- **Pros:** handles new phrasing and multi-step tasks from the first day.
- **Cons:** seconds of latency per step, cost per use, screenshots leave the
  computer, and the safety measures from Section 7 are required.

### Option B2: commands plus a hosted general model, with accessibility tools

Option B, with tools that read the accessibility tree in addition to
screenshots.

- **Effort:** about 2–3 weeks.
- **Pros:** more reliable than screenshots alone, and most steps need no image.
- **Cons:** still a hosted model, and some applications expose little through
  the tree.

### Option C: fully local

Whisper already runs locally. This option adds a local vision-language model
for grounding and a local language model for planning.

- **Open models exist.** UI-TARS-1.5 is one example. Its report lists a
  ScreenSpot-Pro grounding score of 61.6 for the largest size and 49.6 for the
  7 B size.
- **Effort:** about 3–4 weeks.
- **Pros:** nothing leaves the computer, no per-use cost.
- **Cons:** needs a GPU for acceptable speed. A benchmark of small local models
  for home automation found that none of the models up to 1.0 GiB was a usable
  agent, and the first usable one needed about 2.5 GB. The same benchmark
  found that small models overfilled optional parameters and sometimes
  answered in text instead of calling a tool.

### Option D: commands plus agent behind a confirm step

Any option above, with a confirmation step before any action that changes
state.

- **Effort:** about 2 days added to any option.
- **Pros:** the strongest single protection against unwanted actions and
  against injected instructions.
- **Cons:** one extra step per action, which can be tiring for frequent
  commands. A spoken "yes" or a hotkey can keep it fast.

## 9. Recommendation

**Build in this order:**

1. **Command layer with direct interfaces (Option A).** It delivers value
   immediately, is easy to test, and establishes the action interface that the
   agent will reuse.
2. **Confirmation step and abort key.** Add these before connecting any model.
   Confirm actions that change state. Keep a hotkey that stops everything.
3. **Router and hosted model with accessibility tools (Options B2 and D).**
   Start with read-only tools. Enable actions that change state only after the
   command layer and the confirm step are working.
4. **Evaluate a local model (Option C)** once there is a set of real commands
   to measure against. Adopt it if latency and accuracy are acceptable.

**Decisions to make before implementation:**

| Decision | Choices | What it affects |
|---|---|---|
| Which platform first | Windows, Linux or both | Accessibility interface and libraries |
| Where the model runs | Hosted or local | Privacy, cost, latency, hardware |
| Confirmation | Always, for some actions, or never | Safety versus speed |
| Wake word or push to talk | Wake word, hotkey, or neither | How often the assistant reacts by mistake |
| First set of commands | To be listed by the team | Scope of the first version |
| Action execution | Direct, accessibility tree, or coordinates | Reliability and effort |

## 10. Suggested milestones

| Milestone | Content | Done when |
|---|---|---|
| M1 | Connect the handoff point. A transcript triggers a command. | Ten commands work by voice |
| M2 | Confirmation step, abort key and action log | Every state-changing action asks first |
| M3 | Accessibility-tree tools for a few common applications | Five applications driven without coordinates |
| M4 | Router and model for uncovered requests | Unknown phrasing still produces the right action |
| M5 | Local model evaluation | A measured decision on latency and accuracy |

## 11. Decisions taken and open questions

Decisions taken on 2026-12-03 by the project owner:

| Decision | Answer | Consequence for the implementation |
|---|---|---|
| First platform | Windows | Use Windows UI Automation through `pywinauto` or `uiautomation`. Linux stays a later target. |
| Where the model runs | Both hosted and local | The agent needs an interface that hides the provider, so the two can be swapped or used as fallback for each other. |
| Confirmation before actions | Not required | Actions run as soon as the transcript is ready. See the note below. |

**Note on running without confirmation.** This is the owner's decision and this
report follows it. Two consequences should be recorded:

- The command layer is deterministic, so running it without confirmation
  carries limited risk.
- The agent is different. Section 7 lists cases where agents followed
  instructions found in on-screen content. Without a confirmation step, the
  remaining protections are the tool allowlist, the action log, the abort key
  and the voice filter. If an unwanted action happens, it cannot be undone by
  the app.

One safeguard is still recommended and is not a confirmation step: a global
hotkey that stops the agent immediately. It interrupts only when the user
presses it.

Open questions:

- Which applications matter most? This decides whether the accessibility tree
  is sufficient or coordinates are needed.
- Is a GPU available for the local model?
- Which actions should the agent never perform, even when asked by voice?
  Examples: entering passwords, deleting files, payments.
- Is the voice filter expected to be on when actions are enabled?
- What are the first commands to implement?

## 12. Proposed design for the chosen settings

This section turns the decisions into a concrete proposal. It is a proposal
and has not been implemented.

### 12.1 Components

```
Whisper transcript
      │
      ▼
 Router ──► Command layer ──► Executor ──► Windows UI Automation
      │                              │        or direct call, or coordinates
      └──────► Agent loop ───────────┘
                 │
                 ▼
           Model provider ──► hosted model, or local model
```

| Component | Responsibility | New files |
|---|---|---|
| Router | Exact match first. Unknown text goes to the agent. | `commands/router.py` |
| Command layer | Fixed phrases with parameters, mapped to tools. | `commands/grammar.py`, `commands/registry.py` |
| Tools | One Python function per action, with a name, description and argument schema. | `tools/*.py` |
| Executor | Chooses the execution path: direct call, accessibility tree, coordinates. | `actions/executor.py`, `actions/uia.py`, `actions/pointer.py` |
| Agent loop | Sends the request and tool results to the model until the task is done. | `agent/loop.py` |
| Model provider | One interface for hosted and local models. | `agent/providers.py` |
| Abort key | Global hotkey that stops the agent and clears its queue. | `ui/hotkeys.py` |
| Action log | Records every action with its input, path and result. | `actions/log.py` |

### 12.2 Connecting to the existing code

- Replace the body of `_handoff_text` in `ui/main_window.py` with a call to
  the router.
- Run the router and the agent in a `QThread`, in the same way as
  `LiveTranscriptionService`. The interface must stay responsive while the
  model works.
- Show the action in the overlay. `Overlay.show_final` and
  `Overlay.set_detail` already exist and can display the transcript with a line
  such as "Running: set volume to 40".
- `Escape` currently hides the overlay. The abort key should be a separate
  shortcut, so that hiding the overlay does not stop a task by accident.

### 12.3 Model provider

One interface with two implementations:

- **Hosted:** any model that supports tool calling and images. It needs an API
  key stored outside the repository.
- **Local:** a vision-language model that can locate elements on a screenshot,
  served locally, for example with Ollama or a similar runtime. Section 8,
  Option C lists the hardware concerns.

Selection rule: try the local model first when one is configured and loaded.
If it is unavailable or fails, use the hosted model. Log which one answered.

### 12.4 Order of work

| Step | Content | Depends on |
|---|---|---|
| 1 | Tool interface and executor on Windows, with the action log | Nothing |
| 2 | Command layer and router, connected to `_handoff_text` | Step 1 |
| 3 | Abort key | Step 2 |
| 4 | Hosted model provider and agent loop with read-only tools | Step 1 |
| 5 | Agent tools that change state | Steps 3 and 4 |
| 6 | Local model provider and the selection rule | Step 4 |
| 7 | Coordinates fallback for applications without an accessibility tree | Step 5 |

### 12.5 Tests to add

The repository has unit tests for configuration and audio, and none for
actions. Each new component should bring tests that do not need a real
desktop:

- Router: known phrase goes to the command layer, unknown phrase goes to the
  agent.
- Grammar: a phrase with parameters produces the right tool and arguments.
- Executor: the action log records every call, also the failed ones.
- Agent loop: a scripted model response produces the expected tool calls, and
  the loop stops at the step limit.
- Abort: the abort key stops a running agent before its next action.

## 13. Specification of the implementation

This section describes the implementation as it exists in the working copy on
2026-12-03. It records what each part does, which model is used where, and
how to configure it.

### 13.1 Components and files

| Part | Responsibility | File |
|---|---|---|
| Speech to text | Detects speech, filters by speaker, transcribes. Existing code, not changed. | `audio/` |
| Handoff | Passes each final transcript to voice control when control is enabled. | `ui/main_window.py`, `_handoff_text` |
| Command router | Matches fixed phrases such as `mute` or `volume 40 percent`. No model is involved. | `commands/router.py` |
| Tools | One Python function per action, with a description and an argument schema. | `tools.py`, `control_tools.py` |
| Agent loop | Sends the request to the model, runs the tools it asks for, reports back, repeats. | `agent/loop.py` |
| Model providers | Talks to any endpoint in the OpenAI chat-completions format. Tries the local model first, then the hosted one. | `agent/providers.py` |
| Instructions | The system prompt that tells the model how to behave. | `control_setup.py` |
| Worker | Runs commands and the agent on a background thread, so the window stays responsive. | `control_worker.py` |
| Controller | Decides between the command router and the agent, and writes the action log. | `control.py` |
| Desktop backend for Windows | Volume, keyboard, windows, the accessibility tree, screenshots and coordinate clicks. | `actions/windows.py` |
| Key translation | Turns key names such as `ctrl`, `s` into the key string the backend expects. | `actions/keys.py` |
| Action log | One line per action in `actions.jsonl`, in the application data folder. | `actions/log.py` |
| Settings | The `control` section of the configuration file. | `config.py`, `ControlConfig` |
| Desktop check script | Runs each Windows action once and prints the result. | `scripts/check_windows.py` |

### 13.2 Which model does what

The application uses three models. Only one of them was added by this work.

| Task | Model | Where it runs | Chosen by |
|---|---|---|---|
| Speech to text | faster-whisper, default size `base` | Local, on the CPU or GPU | Existing setting `transcription.model_size` |
| Fixed commands | No model. Phrases are matched by text. | Local | The phrases in `control_tools.py` |
| Requests that match no command | Any model that supports both images and tool calling | Local first, hosted as a fallback | `control.local_model` and `control.hosted_model` |

The agent model must support two things at the same time:

- **Tool calling**, so it can name a tool and its arguments.
- **Images**, so it can read a screenshot.

A model that has only one of the two is not enough. Among the models listed on
the Ollama library page, the following carry both the `vision` and the `tools`
tags: `qwen3-vl` (2b to 235b), `mistral-small3.1` (24b),
`nemotron-3.5-super` (120b), `nemotron-3.5-bolt` and `lfm3-vl` (2b).
Several well-known vision models do not support tools, for example `llava`,
`llama3.2-vision` and `qwen2.5vl`. A third-party guide reports the same
distinction. Before relying on a model, check it on the machine with
`ollama show <model>` and look for `tools` in the capabilities.

Ollama exposes the OpenAI-compatible endpoint at `http://localhost:11434/v1`.
Its documentation lists vision, base64-encoded images and tools as supported
on `/v1/chat/completions`. This is why one provider class serves both the
local and the hosted model.

### 13.3 Settings

All settings are in the `control` section of the configuration file. The file
is in the application data folder. On Windows that is `%APPDATA%\VoiceScope`.

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `false` | Voice control is off until this is `true`. |
| `prefer_local` | `true` | Reserved. The provider order is local first in any case. |
| `local_url` | `http://localhost:11434/v1` | Address of the local model server. |
| `local_model` | empty | Name of the local model, for example `qwen3-vl:8b`. Empty means no local model. |
| `hosted_url` | `https://openrouter.ai/api/v1` | Address of the hosted model provider. |
| `hosted_model` | empty | Name of the hosted model. Empty means no hosted model. |
| `max_steps` | `15` | The agent stops after this many tool calls. Allowed range is 1 to 60. |

Example of a complete section:

```json
"control": {
  "enabled": true,
  "local_url": "http://localhost:11434/v1",
  "local_model": "qwen3-vl:8b",
  "hosted_url": "https://openrouter.ai/api/v1",
  "hosted_model": "provider/model-name",
  "max_steps": 15
}
```

The API key for the hosted model is not stored in this file. It is read from
the environment variable `VOICESCOPE_API_KEY`. At least one model name must be
set, otherwise voice control reports that no model is configured.

The settings window does not yet have fields for this section. The values
have to be edited in the file.

### 13.4 What happens to one spoken sentence

1. The audio pipeline produces the final transcript.
2. If voice control is enabled, the transcript goes to the worker thread.
3. The command router compares the text with the fixed phrases. A match is
   executed at once, without a model.
4. If no phrase matches, the agent sends the transcript, the tool list and the
   instructions to the local model. When the local model cannot be reached, the
   request goes to the hosted model.
5. The model answers with a tool call or with a final sentence. For a tool
   call, the worker runs the tool and sends the result back to the model.
6. A screenshot is sent to the model as an image. Every other result is sent as
   text.
7. The loop ends when the model gives a final sentence, when `max_steps` is
   reached, or when the user stops it.
8. Every tool call is written to `actions.jsonl`, with its arguments, whether it
   came from a command or from the agent, and whether it succeeded.

### 13.5 Commands and tools

Fixed phrases, matched without a model:

| Phrase | Action |
|---|---|
| `mute`, `mute the sound`, `mute audio` | Mute the sound. |
| `unmute`, `unmute the sound`, `sound on` | Unmute the sound. |
| `volume <level> percent`, `set volume to <level>` | Set the master volume. |
| `open <name>`, `launch <name>`, `start <name>` | Start a program. |

Tools available to the agent:

| Tool | How it reaches the desktop | Preference |
|---|---|---|
| `set_volume`, `mute`, `unmute` | Direct interface to the audio device | 1, direct |
| `launch` | Starts the program through the system | 1, direct |
| `list_windows` | Reads the list of visible windows | 2, accessibility |
| `read_controls` | Lists buttons, fields and menus of a window | 2, accessibility |
| `click_control` | Activates a control by its visible name | 2, accessibility |
| `press_keys` | Sends keys or types text | 2, accessibility |
| `focus_window` | Brings a window to the front | 2, accessibility |
| `screenshot` | Saves an image of the screen | 3, coordinates |
| `click` | Clicks at screen coordinates | 3, coordinates |
| `wait` | Pauses for up to 30 seconds | none |

The instructions ask the model to read the controls of a window before it
presses anything, and to click at coordinates only when no control can be
found.

### 13.6 Stopping and limits

- **Step limit.** The agent stops after `max_steps` tool calls, 15 by default.
- **Stop key.** `Ctrl+Shift+Esc` in the application window stops the agent
  before its next action. It works only while the application window has
  focus. A key that works from every application has not been implemented.
- **Unknown tools.** The agent does not run a tool that is not in the list
  above. It reports the unknown tool back to the model.
- **Typed text.** When the model asks to type text, characters that would
  otherwise act as keys are sent as plain characters.

### 13.7 What is verified and what is not

Verified by tests on a Linux machine without a desktop: the command router,
the agent loop, the provider and its fallback, the image message, the worker
and its stop function, the action log, the settings, and the path from the
application window to the action and back. The test suite has 106 tests, of
which one is skipped.

Not verified, because it needs a Windows desktop and a real model:

- Every Windows desktop action in `actions/windows.py`. The calls follow the
  documentation of `pywinauto` and `pycaw`, and were never run.
- The agent with a real local or hosted model. The tests use a scripted model.
- How well a given model reads screenshots and chooses controls.
- Speech recognition and the microphone, which this work did not change.

To check the Windows actions on the target machine:

```powershell
uv sync --extra control
.venv\Scripts\python scripts\check_windows.py
```

The script sets the volume to 30 percent, opens Notepad, types text into it,
takes a screenshot and closes it.

### 13.8 Known limitations

- **Commands take precedence over the agent.** The phrase `open <name>` matches
  every sentence that starts with "open", so a request such as
  "open my budget file" starts a program with that name instead of going to
  the agent.
- **No confirmation step.** This follows the owner's decision in Section 11.
  The agent acts as soon as the model asks for a tool.
- **Voice filter off by default.** Any speech that reaches the microphone can
  be executed. Enabling the speaker filter limits commands to one voice.
- **Screenshots leave the machine when the hosted model is used.** With the
  local model they stay on the computer.
- **Windows only.** On other systems voice control does not start, and the
  application reports this in the event list.

## 14. Sources

- Anthropic, Computer use tool (documentation):
  https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool
- Anthropic, Best practices for computer and browser use:
  https://claude.com/resources/articles/best-practices-for-computer-and-browser-use-with-claude
- Anthropic, Browser and computer use with the SDK toolsets:
  https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-sdk
- Snorkel AI, OSWorld 2.1: Long-Horizon Computer-Use Benchmark (Sep 2026):
  https://snorkel.ai/osworld-2-1-long-horizon-computer-use-evaluation
- Presenc.ai, OSWorld Computer-Use Leaderboard 2026:
  https://presenc.ai/research/osworld-computer-use-leaderboard-2026
- ByteDance Seed, UI-TARS-1.5:
  https://seed.bytedance.com/en/ui-tars
- Cloud Security Alliance, Computer-Use Agent Safety Blind Spots (Apr 2026):
  https://labs.cloudsecurityalliance.org/wp-content/uploads/2026/04/CSA_research_note_computer-use-agent-safety-blindspots_20260415-csa-styled.pdf
- Invisible Ink Threats: Adversarial Goals Behind Legitimate Tasks in
  Computer-Use Agents: https://arxiv.org/pdf/2608.02018
- How Vulnerable Are AI Agents to Indirect Prompt Injections?
  https://arxiv.org/html/2603.15714
- FlaUI in practice, UI automated testing for desktop apps:
  https://comcomponent.com/en/blog/windows-desktop-ui-automation-testing
- Microsoft Learn, UI Automation Invoke control pattern:
  https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-implementinginvoke
- Pando85, Small local models for a voice assistant (measurements):
  https://pando85.github.io/homelab/voice-assistant/experiments/small-local-models/
- Selection Is Retrieval, Abstention Is Not (on-device tool routing):
  https://arxiv.org/html/2609.18672
- An Offline, Privacy-First, Cross-Platform Hold-to-Talk Voice-Dictation
  System: https://arxiv.org/html/2607.28878
- Talon: In-Depth Review (voice coding experience):
  https://handsfreecoding.org/2021/12/12/talon-in-depth-review
- Simular, GUI Automation Tools in 2026 (library comparison):
  https://platform.simular.ai/compare/gui-automation-tools
