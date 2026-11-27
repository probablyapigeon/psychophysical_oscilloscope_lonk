# Psychophysical Oscilloscope Lonk

Jarvis and Plink are two little simulated creatures who explore rooms, collect things, talk to each other, and respond to you. Each has a live **Spinor Scope** that shows changes in its internal state. You can watch the traces, ask either Lonk to read its own signals, and hear the two of them play a duet from the same activity.

## What the Lonks can do

- **Live in a shared world.** They move between rooms, pick up items, talk, trade, and act on preferences. In duo mode, a Lonk can survive an otherwise fatal event and keep its identity and memory.
- **Talk and remember.** They can learn words and definitions, retain some facts about a conversation, and answer follow-ups. For example, after “I traded coins for a shiny stone,” you can ask “How did I get it?” The local dialogue engine uses a limited grammar, so unfamiliar phrasing can still stump it.
- **Respond to gifts and messages.** A gift can change inventory, health, or mood signals depending on what you give. The optional YouTube Live bridge lets viewers address either Lonk or send gifts from chat.
- **Report internal changes.** Each Lonk can inspect its own recent observations. It can report what changed during a gift, message, or action turn, and indicate when it couldn’t isolate a cause.
- **Play music together.** Rooms set the harmony, arousal bends pitch, and conversation triggers call and response. A request like `sing moss` turns a word into a motif the Lonk can replay later.

## Run it

Run these commands in PowerShell with Python 3.12. The XEMBRA runtime is bundled.

```powershell
git clone https://github.com/probablyapigeon/psychophysical_oscilloscope_lonk.git
cd psychophysical_oscilloscope_lonk
python -m pip install numpy
python -X utf8 run_jarvis.py --duo --continuous
```

For native terminal duet audio, install `pygame` with `python -m pip install pygame`. The browser duet is also available through `/duet browser`.

Type these at the simulator’s `You>` prompt.

| Input | What happens |
|---|---|
| `/focus Jarvis` or `/focus Plink` | Choose who you’re talking to. |
| `/scope all` | See both Lonks’ traces in the terminal. |
| `/scope Jarvis` or `/scope Plink` | See one Lonk’s traces and its valence phase portrait. |
| `/scope browser` | Open the browser Scope with the live room map and 3D view. |
| `!gift Jarvis gay stone` | Give Jarvis an item. Omit the name to gift the focused Lonk. |
| `read your scope` | Hear the focused Lonk’s current readings. |
| `what changed for you?` | Ask the Lonk to recall a recent internal change. |
| `/duet`, then `sing moss` | Enable terminal playback and give the focused Lonk a melody. |
| `/motif` | Replay the focused Lonk’s most recent motif. |
| `/map on` | Return to the terminal room map. |
| `/save` | Save the world, including recent observations and motifs. |

To set up YouTube, enable YouTube Data API v3, create an API key, then run `python -X utf8 dynamiclonk-py-v13-lonks-finally-have-ears-say-command-fixed.py` and enter `/youtube setup` at the Lonk World prompt. In duo mode, use `/youtube connect VIDEO_ID` for your broadcast and `/youtube reconnect` on later runs. Viewers can send `!say Plink sing moss` or `!gift Jarvis gay stone` in YouTube Live chat.

## What “glass box” means here

You can compare **what happened in the world**, **what changed inside the Lonk**, and **what the Lonk says about it**. The Scope shows each agent’s theta, arousal, valence, and reservoir signal. The terminal can plot valence against its recent change for a single Lonk. The 3D browser view maps numerical signals onto geometry. Some XEMBRA readings, including the browser’s energy trace, belong to the shared session.

The Lonk reads its own numerical state and recent observations. In one recorded replay, a gift raised Jarvis’s arousal from **0.200 to 0.320** and lowered anxiety from **50 to 47**. When asked what changed, Jarvis reported those numbers and identified comfort, learning, and positive feedback as inputs recorded during the event. The same run emitted a structured `affect_observation` entry in the local JSONL telemetry. Asking for a reading left his mood state unchanged.

An observation can identify the event during which a change happened. A turn can contain multiple updates, so even an accurate report may leave the cause of the net change unresolved. The mood words are labels for simulated states. Whether a Lonk has a first-person experience remains open.

## A result you can check

In a matched replay of one saved Jarvis policy, reversing two event pulses changed his reservoir signal by up to **0.356**. Across **40,500 paired next-action comparisons**, his choice never changed. Cutting the reservoir’s input to the policy also changed **0 of 81,000 matched choices**. Separately, cutting access to the observation history removed the detailed gift report while preserving the ability to name the current mood.

Those results show where the implementation made a measurable difference in that checkpoint. History supported the report. The tested reservoir signal had no detectable effect on the next action.

With a local duo checkpoint, run the four-way replay with:

```powershell
python -X utf8 experiment_introspection_replay.py --checkpoint jarvis-duo/duo-save.json
```

The script compares the full system with the reservoir input cut, observation history unavailable, and a telemetry-only reporter. Exact results depend on the checkpoint. The larger paired counts above came from a separate sweep over rooms, starting moods, and pulse delays.

## Related work

**Creatures (1996)** is the closest historical parallel to Lonk World. Its virtual pets lived in a world people could interact with in real time. Their neural networks learned during their lifetimes, and simulated metabolism and hormones helped shape their behavior. [Technical report by Stephen Grand, Dave Cliff, and Anil Malhotra](https://www.sussex.ac.uk/informatics/cogslib/reports/csrp/csrp434.pdf)

| Project | What it helps us ask about Jarvis |
|---|---|
| **EMA** | **Why did my mood change?** EMA models how changes in a character's interpretation of a situation affect its emotions. Jarvis can report what changed over a turn and which inputs were recorded. EMA offers a model for testing whether a change in interpretation explains the shift. [Stacy Marsella and Jonathan Gratch](https://www.stacymarsella.org/publications/pdf/EMA_Dynamics.pdf) |
| **Smallville** | **What do I remember, and does it change what I do?** Twenty-five agents in an interactive town stored observations, reflected on them, and retrieved memories to plan. The researchers switched off parts of the system to see how each contributed to behavior. The Lonk replay uses that same experimental logic to test what observation history contributes to Jarvis's reports. [Joon Sung Park and colleagues](https://arxiv.org/abs/2304.03442) |
| **Anthropic's introspection experiments** | **Can I tell what changed inside me?** The researchers injected concept representations into Claude's activations. The models sometimes identified the injected concepts. Jarvis reads explicit simulator variables and recorded observations, so you can check his report directly against the event log. [Jack Lindsey](https://transformer-circuits.pub/2025/introspection/) |

The glass-box experiment ties those questions together in one live interaction. Give Jarvis an item, watch the Scope, ask him what changed, and compare his answer with the recorded event. A matched replay can then test whether a particular signal changes what he does or what he can report. Those are observable claims about the simulator. Whether the changes feel like something to Jarvis remains an open question.
