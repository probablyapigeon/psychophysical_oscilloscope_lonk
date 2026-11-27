"""Interactive single-Lonk launcher for the local Dynamic Lonk engine."""

import argparse
from contextlib import redirect_stdout
import importlib.util
import json
from importlib.machinery import SourceFileLoader
from pathlib import Path
from queue import Empty, Queue
import sys
from threading import Thread
import time
import webbrowser
from xml.sax.saxutils import escape

from jarvis_dialogue import JarvisDialogue
from jarvis_library import Library
from jarvis_reservoir import MODES, Reservoir
from jarvis_scope import Scope
from jarvis_telemetry import Telemetry, persona
from jarvis_duet import Duet
from jarvis_introspection import Introspection
from jarvis_terminal import TerminalAudio, duet_panel, scope_panel
from lonk_exit_policy import ExitPolicy

ENGINE_FILE = Path(__file__).with_name(
    "dynamiclonk-py-v13-lonks-finally-have-ears-say-command-fixed.py"
)
XEMBRA_ROOT = Path(__file__).resolve().with_name("xembra_runtime")
SAPI_ASYNC_XML = 1 | 8
SAPI_PURGE_ASYNC = 1 | 2
SAVE_FILE = Path(__file__).with_name("jarvis-solo-save.json")

spec = importlib.util.spec_from_file_location("jarvis_lonk_engine", ENGINE_FILE)
engine = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = engine
spec.loader.exec_module(engine)


def load_xembra():
    source = str(XEMBRA_ROOT / "XEMBRAROBOT.PY")
    loader = SourceFileLoader("jarvis_xembra_runtime", source)
    runtime_spec = importlib.util.spec_from_loader(loader.name, loader)
    runtime = importlib.util.module_from_spec(runtime_spec)
    sys.path.insert(0, str(XEMBRA_ROOT))
    try:
        loader.exec_module(runtime)
    finally:
        sys.path.pop(0)
    return runtime


def share_turn(xembra, lonk, message):
    """Translate the XEMBRA turn into a bounded Lonk experience."""
    previous = xembra.get_creature_state()
    xembra.creature_reply(message)
    current = xembra.get_creature_state()
    connection_gain = sum(current[key] - previous[key] for key in ("attachment", "relationship"))
    learning = max(0.0, min(1.0, current["novelty"]))
    comfort = max(0.0, min(2.0, connection_gain))
    lonk.experience(learning=learning, comfort=comfort)
    return current['response']['style']


class JarvisGrammar(engine.DialogueGenerator):
    conversational_swearing = True

    def _conversation_reply(self, text, memory, partner):
        if getattr(getattr(self.lonk, "world", None), "duet", None):
            word = Duet.WORD.fullmatch(text)
            if word:
                return f"I can play a melody for {word[1]}."
        return super()._conversation_reply(text, memory, partner)

    def _unhandled_turn(self, text, memory, partner):
        if self._external_speaker(partner):
            if memory.get("skip_generic_clarification"):
                return "I could not place that in our conversation."
            if memory.get("last_reply") == "What do you mean?":
                return "I missed that. We can start a new topic."
            if memory.get("last_reply") == "I missed that. We can start a new topic.":
                return self._contribution(memory)
            return "What do you mean?"
        return super()._unhandled_turn(text, memory, partner)

    def _wordplay(self, reply, state):
        # Keep learned words available for recall without inserting them into
        # arbitrary emotion, need, or greeting slots.
        return reply


class JarvisWorld(engine.LonkWorld):
    def _load_config(self, config_file):
        return {
            "semantic_trace_path": None,
            "world": {
                "starting_population": 1,
                "max_population": 1,
                "arrival_chance": 0,
            },
        }

    def remembered_item_intent(self, lonk):
        # An empty inventory is the deficit addressed by a generic item clue.
        if lonk.items:
            return None
        civ = self.civilization
        rooms = {name.casefold(): name for name in civ.rooms}
        for event in reversed(lonk.memory.get("events", [])):
            if not event.get("player"):
                continue
            message = event["message"].strip().rstrip(".")
            prefix = "there is "
            if not message.casefold().startswith(prefix):
                continue
            item, separator, room = message[len(prefix):].rpartition(" in ")
            room = rooms.get(room.strip().casefold())
            if not separator or not room:
                continue
            for article in ("an ", "a "):
                if item.casefold().startswith(article):
                    item = item[len(article):]
                    break
            item = item.strip()
            if not item:
                continue
            if lonk.territory == room:
                if any(entry["name"].casefold() == item.casefold()
                       for entry in civ.rooms[room]["dropped"]):
                    return {"verb": "take", "object": {"name": item}}
            elif civ.next_room(lonk.territory, room) != lonk.territory:
                return {"verb": "seek_item", "object": {"name": item, "room": room}}
        return None

    def attach_reservoir(self, lonk):
        original_state = lonk.brain.get_state_vector

        def state_with_history(agent):
            state = original_state(agent)
            state[31] = self.reservoir_for(agent).signal()
            return state

        lonk.brain.get_state_vector = state_with_history

    def reservoir_for(self, lonk):
        if hasattr(self, "reservoirs"):
            return self.reservoirs[lonk.semantic_id]
        return self.reservoir

    def world_tick(self):
        before = {}
        for lonk in self.lonks:
            if lonk.alive:
                self.reservoir_for(lonk).step()
                before[lonk.semantic_id] = (lonk.territory, shiny_count(lonk))
        if getattr(self, "compact_ticks", False) and not getattr(self, "live_map_enabled", False):
            self._advance_world_tick()
        else:
            super().world_tick()
        for lonk in self.lonks:
            previous = before.get(lonk.semantic_id)
            if previous is None:
                continue
            place, shinies = previous
            brain = self.reservoir_for(lonk)
            if lonk.territory != place:
                brain.pulse("travel")
            if shiny_count(lonk) > shinies:
                brain.pulse("shiny")

    def setup_weight_programming(self):
        """The comparison programmer requires a second Lonk."""


def shiny_count(lonk):
    return sum(bool(item.get("shiny")) for item in lonk.items)


def run(population=1, save_file=None, open_scope=False, auto_ticks=0, continuous=False,
        use_exit_policy=False, exit_temperature=0.05, tick_seconds=None):
    if tick_seconds is None:
        tick_seconds = 4.0 if population == 2 else 0.55
    save_file = save_file or SAVE_FILE
    save_file.parent.mkdir(parents=True, exist_ok=True)
    world = JarvisWorld(num_lonks=0)
    saved = {}
    if save_file.is_file():
        world.load(save_file)
        with save_file.open() as stream:
            saved = json.load(stream)
    else:
        names = ("Jarvis", "Plink", "Gronk", "Krip", "Pip")
        world.lonks.extend(engine.Lonk(name=name, world=world) for name in names[:population])
    world.starting_population = world.max_population = population
    world.arrival_chance = world.rebirth_chance = 0
    world.live_map_enabled = population == 2
    world.evolve_to_survive = population == 2
    world.allow_spontaneous_player_crush = population != 2
    world.compact_ticks = population > 1
    world.reservoirs = {}

    xembra = load_xembra()
    telemetry = Telemetry(save_file.with_name("jarvis-telemetry.jsonl"))
    scope = Scope(telemetry)
    scope.update_map(world)
    duet = Duet(scope, saved.get("jarvis_duet_motifs")) if population == 2 else None
    world.duet = duet
    terminal_view, scope_agent = "map", None

    def terminal_panel(width, height):
        if terminal_view == "scope":
            return "SPINOR SCOPE", scope_panel(scope, width, height, scope_agent)
        if terminal_view == "duet":
            return "LONK DUET", duet_panel(scope, bool(duet.audio), height)
        return None

    world.terminal_panel = terminal_panel

    def redraw_terminal():
        view = getattr(world, "_live_view", None)
        if view and view.enabled and view.fits_terminal():
            view.draw(force=True)
        else:
            panel = terminal_panel(90, 24)
            if panel:
                title, lines = panel
                print(title, *lines, sep="\n")

    def select_terminal(view):
        nonlocal terminal_view
        terminal_view = view
        world.live_map_enabled = True
        redraw_terminal()

    def show_viewer_chat(agent, command, body):
        scope.sample(world, agent, xembra, "chat", action=f"youtube:{command}")
        if duet and command == "say":
            duet.viewer_motif(agent, body)

    world.on_youtube_chat = show_viewer_chat

    if use_exit_policy:
        def emit_fork(event, agent, **payload):
            telemetry.write(event, world.tick, event=event, session_id=telemetry.session,
                            tick_index=world.tick, agent_id=agent.semantic_id, **payload)
            if event == "fork_decision":
                scope.sample(world, agent, xembra, event, fork_decision_id=payload["fork_decision_id"],
                             high_conflict=payload["high_conflict"])

        world.exit_policy = ExitPolicy(emit_fork, exit_temperature)

    def log_action(agent, action, room_before):
        scope.sample(world, agent, xembra, "action", action=action, room_before=room_before)

    def restore_brain(agent):
        if agent.semantic_id in world.reservoirs:
            return
        saved_brains = saved.get("jarvis_reservoirs") or {}
        brain = saved_brains.get(agent.semantic_id) or (saved.get("jarvis_reservoir") if population == 1 else None) or {}
        mode = brain.get("mode", "penrose")
        world.reservoirs[agent.semantic_id] = Reservoir(mode if mode in MODES else "penrose", brain)
        agent.dialogue_generator = JarvisGrammar(agent)
        world.attach_reservoir(agent)
        observer = agent.introspection = Introspection(
            agent, engine.XEMBRA_EMOTIONS,
            lambda entry: telemetry.write("affect_observation", entry["tick"], agent_id=agent.semantic_id,
                                          agent_name=agent.name, observation=entry),
            (saved.get("jarvis_observations") or {}).get(agent.semantic_id, ()),
        )
        act, experience, receive_gift, respond = agent.act, agent.experience, agent.receive_gift, agent.respond_to_player

        def observed_act(action=None):
            verb = action.get("verb", "action") if isinstance(action, dict) else action
            with observer.observe(f"my {verb} turn" if verb else "my turn"):
                return act(action)

        def observed_experience(valence=0.0, learning=0.0, trauma=0.0, comfort=0.0):
            with observer.observe("a direct state update"):
                observer.note_experience(valence, learning, trauma, comfort)
                return experience(valence, learning, trauma, comfort)

        def observed_gift(kind):
            with observer.observe(f"receiving {kind}"):
                return receive_gift(kind)

        def observed_response(message, speaker="Player"):
            query = observer.query(str(message))
            if query and (speaker == "Player" or str(speaker).startswith("YouTube:")):
                return observer.reply(query, str(message))
            with observer.observe("reading a message"):
                return respond(message, speaker)

        agent.act = observed_act
        agent.experience = observed_experience
        agent.receive_gift = observed_gift
        agent.respond_to_player = observed_response
        telemetry.attach(agent, log_action)
        receive = agent.hear

        def route_hear(speaker, message, is_player=False):
            if is_player and observer.query(str(message)):
                return
            with observer.observe("hearing a message" if is_player else "hearing another Lonk"):
                if use_exit_policy:
                    result = world.exit_policy.hear(agent, receive, speaker, message, is_player)
                else:
                    result = receive(speaker, message, is_player)
                if duet:
                    duet.hear(agent, speaker)
                return result

        agent.hear = route_hear
        shift = agent.paradigm_shift

        def log_paradigm_shift(tick=None):
            before = dict(agent.will)
            burned = len(agent.axioms)
            shift(tick)
            after = dict(agent.will)
            scope.sample(world, agent, xembra, "paradigm_shift", paradigm_shift={
                "axioms_burned": burned,
                "question": agent.paradigm,
                "focus": agent.paradigm_focus,
                "will_before": before,
                "will_after": after,
                "will_delta": {action: value - before[action] for action, value in after.items()},
            })

        agent.paradigm_shift = log_paradigm_shift

    for lonk in world.lonks:
        restore_brain(lonk)
        scope.sample(world, lonk, xembra, "start")
        if duet and lonk.alive:
            duet.sample(lonk)
    focus = next((agent.name for agent in world.lonks if agent.alive), None)
    history = save_file.with_name("jarvis_generated.py")
    dialogues = {}
    library = Library(save_file.with_name("jarvis-library"))
    voice = None

    def dialogue_for(agent):
        key = agent.semantic_id if agent else None
        if key not in dialogues:
            prior = (saved.get("jarvis_dialogues") or {}).get(key)
            if prior is None and population == 1:
                prior = saved.get("jarvis_dialogue")
            dialogues[key] = JarvisDialogue(prior, history=history)
        return dialogues[key]

    def tick_once():
        for agent in world.pending_births:
            restore_brain(agent)
        telemetry.actions.clear()
        world.world_tick()
        scope.update_map(world)
        for agent in world.lonks:
            agent.introspection.sync()
            if duet and agent.alive:
                duet.sample(agent)
            if use_exit_policy:
                world.exit_policy.update(agent)
            scope.sample(world, agent, xembra, "world_tick",
                         action=telemetry.actions.get(agent.semantic_id))
        if terminal_view != "map":
            redraw_terminal()
        agent = next((member for member in world.lonks if member.name == focus), None)
        if agent is not None and telemetry.exposure:
            values = persona(agent, xembra)
            telemetry.sample(world.tick, "world_tick", values)
            if not agent.alive:
                print(telemetry.stop(world.tick, values))

    def run_ticks(count):
        if not 1 <= count <= 120:
            print("Use /auto followed by a tick count from 1 to 120.")
            return
        print(f"Auto-running {count} ticks. Ctrl+C pauses.")
        try:
            for i in range(count):
                if not any(agent.alive for agent in world.lonks):
                    break
                tick_once()
                if i + 1 < count:
                    time.sleep(tick_seconds)
        except KeyboardInterrupt:
            print("Auto-run paused.")
        print(f"World tick {world.tick} | {sum(agent.alive for agent in world.lonks)} living Lonks")

    commands = Queue()
    console = None
    if population == 2 and sys.platform == "win32" and sys.stdin.isatty():
        import msvcrt
        console = msvcrt
    typed = ""

    def read_console(deadline):
        nonlocal typed
        while typed or deadline is None or time.monotonic() < deadline or console.kbhit():
            if not console.kbhit():
                time.sleep(0.05)
                continue
            key = console.getwch()
            if key in ("\x00", "\xe0"):
                console.getwch()
            elif key in ("\r", "\n"):
                message, typed = typed.strip(), ""
                print()
                return message
            elif key == "\x1a":
                return None
            elif key == "\x1b":
                typed = ""
                print("\r\x1b[K", end="", flush=True)
                deadline = None if deadline is None else time.monotonic() + tick_seconds
            elif key == "\b" and typed:
                typed = typed[:-1]
                print("\b \b", end="", flush=True)
            elif key.isprintable():
                if not typed:
                    print("\rYou> ", end="", flush=True)
                typed += key
                print(key, end="", flush=True)
        raise Empty

    def read_commands():
        try:
            while True:
                message = input("You> ").strip()
                commands.put(message)
                if message.lower() in {"/quit", "/exit"}:
                    return
        except EOFError:
            commands.put(None)

    def show_scope():
        try:
            url = scope.start()
            print(f"Oscilloscope: {url}")
            if duet:
                print(f"Lonk duet: {url}duet")
            webbrowser.open(url)
        except OSError as error:
            print(f"Could not start the oscilloscope: {error}")

    print(f"Jarvis | {population} Lonk{'s' if population != 1 else ''}, one world")
    print("Type to talk. Enter advances a tick. /state /memory /brain /xembra /learning /code /good /retry /tts on /tts off /save /quit")
    if population > 1:
        print("Use /focus to list the flock, or /focus Plink to talk to Plink.")
    print("Reference tools: /library /ask /wiki /remember /watch /at")
    print("Experiment tools: /map /items /scope /auto on|off|<ticks> /weights /stim <label> /drift /stim stop")
    if duet:
        print("Terminal views: /scope all | /scope Jarvis | /scope Plink | /duet | /map on")
    lonk = None
    try:
        if open_scope:
            show_scope()
        if auto_ticks:
            run_ticks(auto_ticks)
        next_tick = time.monotonic() + tick_seconds
        if console is None:
            Thread(target=read_commands, daemon=True).start()
        if continuous:
            print(f"Continuous auto-run enabled ({tick_seconds:g}s per tick). Use /auto off to pause.")
        while True:
            try:
                if console is not None:
                    message = read_console(next_tick if continuous else None)
                elif continuous:
                    message = commands.get(timeout=max(0, next_tick - time.monotonic()))
                else:
                    message = commands.get()
            except Empty:
                if any(agent.alive for agent in world.lonks):
                    tick_once()
                    next_tick = time.monotonic() + tick_seconds
                else:
                    continuous = False
                    print("Auto-run paused. No living Lonks remain.")
                continue
            if message is None:
                break
            if console is not None:
                next_tick = time.monotonic() + tick_seconds
            name, _, argument = message.partition(' ')
            command = message.lower()
            lonk = next((agent for agent in world.lonks if agent.alive and agent.name == focus), None)
            if lonk is None:
                lonk = next((agent for agent in world.lonks if agent.alive), None)
                focus = lonk.name if lonk else None
            dialogue = dialogue_for(lonk)
            if command in {"/quit", "/exit"}:
                break
            if name.casefold() in ("!gift", "/gift"):
                item = argument.strip()
                first, _, remaining = item.partition(" ")
                named = next((agent for agent in world.lonks
                              if agent.name.casefold() == first.casefold()), None)
                recipient = named or lonk
                if named:
                    item = remaining.strip()
                if not item or recipient is None or not recipient.alive:
                    print("Use !gift <item> or !gift <living Lonk> <item>.")
                else:
                    result = recipient.receive_gift(item)
                    print(f"{recipient.name} received {item}. {result}")
                    scope.sample(world, recipient, xembra, "chat", action="terminal:gift")
            elif name.casefold() == "/youtube":
                if argument.strip().lower() == "setup":
                    print("Use /youtube setup in Lonk World to enter your key, then reconnect here.")
                else:
                    try:
                        print(world.youtube_command(argument))
                    except (OSError, ValueError) as error:
                        print(f"YouTube: {error}")
            elif name.casefold() in {"/library", "/ask", "/wiki", "/remember", "/watch", "/at"}:
                try:
                    print(library.command(name.casefold(), argument.strip()))
                except (OSError, ValueError) as error:
                    print(f"Jarvis: {error}")
            elif command == "/tts on":
                try:
                    if voice is None:
                        from win32com.client.dynamic import Dispatch

                        voice = Dispatch("SAPI.SpVoice")
                    print("Voice enabled.")
                except Exception as error:
                    print(f"Voice unavailable: {error}")
            elif command == "/tts off":
                if voice is not None:
                    voice.Speak("", SAPI_PURGE_ASYNC)
                    voice = None
                print("Voice disabled.")
            elif command in {"/auto on", "/auto off"}:
                continuous = command == "/auto on"
                next_tick = time.monotonic() + tick_seconds
                print("Continuous auto-run enabled." if continuous else "Continuous auto-run paused.")
            elif name.casefold() == "/auto":
                try:
                    count = int(argument.strip())
                except ValueError:
                    print("Use /auto followed by a tick count from 1 to 120.")
                else:
                    run_ticks(count)
            elif command == "/map":
                print(world.civilization.command("map", ""))
            elif command in {"/map on", "/map off"}:
                terminal_view = "map"
                world.live_map_enabled = command == "/map on"
                world.compact_ticks = not world.live_map_enabled
                print("Live terminal map " + ("on." if world.live_map_enabled else "off."))
            elif command == "/items":
                rooms = world.civilization.rooms
                drops = [(room, item["name"]) for room, data in rooms.items()
                         for item in data["dropped"]]
                if drops:
                    for room, item in drops:
                        print(f"{room} | {item}")
                else:
                    print("There are no items on the ground.")
            elif name.casefold() == "/focus":
                target = next((agent for agent in world.lonks if agent.alive and agent.name.casefold() == argument.strip().casefold()), None)
                if target:
                    if telemetry.exposure and lonk is not None and target is not lonk:
                        print(telemetry.stop(world.tick, persona(lonk, xembra)))
                    focus = target.name
                    print(f"Now talking to {focus}.")
                else:
                    print("Living Lonks: " + ", ".join(agent.name for agent in world.lonks if agent.alive))
                    print(f"Current focus: {focus or 'none'}")
            elif command == "/save":
                pending = save_file.with_suffix(".tmp")
                world.save(pending)
                with pending.open() as stream:
                    next_save = json.load(stream)
                prior = saved.get("jarvis_dialogues") or {}
                next_save["jarvis_dialogues"] = {**prior, **{key: policy.snapshot() for key, policy in dialogues.items() if key}}
                next_save["jarvis_reservoirs"] = {key: brain.snapshot() for key, brain in world.reservoirs.items()}
                next_save["jarvis_observations"] = {
                    agent.semantic_id: list(agent.introspection.history) for agent in world.lonks
                }
                if duet:
                    next_save["jarvis_duet_motifs"] = duet.motifs
                if population == 1 and lonk:
                    next_save["jarvis_dialogue"] = dialogue.snapshot()
                    next_save["jarvis_reservoir"] = world.reservoir_for(lonk).snapshot()
                with pending.open("w") as stream:
                    json.dump(next_save, stream, indent=2)
                pending.replace(save_file)
                saved = next_save
                print(f"Saved Jarvis to {save_file.name}.")
            elif name.casefold() == "/duet" and duet:
                option = argument.strip().casefold()
                if option == "browser":
                    webbrowser.open(scope.start() + "duet")
                elif option == "off":
                    if duet.audio:
                        duet.audio.close()
                        duet.audio = None
                    select_terminal("duet")
                elif option in ("", "on"):
                    if not duet.audio:
                        try:
                            duet.audio = TerminalAudio()
                        except (ImportError, RuntimeError, OSError) as error:
                            print(f"Terminal audio unavailable: {error}. Try /duet browser.")
                        else:
                            for agent in world.lonks:
                                if agent.alive and not duet.recall(agent):
                                    duet.play(agent, "room")
                    select_terminal("duet")
                else:
                    print("Use /duet, /duet off, or /duet browser.")
            elif command == "/motif" and duet:
                if lonk is None or not duet.recall(lonk):
                    print("This Lonk has no melody to recall yet. Try singing a word first.")
            elif name.casefold() == "/brain":
                if lonk is None:
                    print("There is no living Lonk to measure.")
                    continue
                mode = argument.strip().lower()
                reservoir = world.reservoir_for(lonk)
                if mode in MODES and mode != reservoir.mode:
                    reservoir = world.reservoirs[lonk.semantic_id] = Reservoir(mode)
                    scope.sample(world, lonk, xembra, "wiring_change")
                    print("Switched wiring and reset the reservoir activity.")
                elif mode and mode not in MODES:
                    print("Use /brain penrose, /brain grid, or /brain classic.")
                    continue
                print(f"Brain: {reservoir.mode} | {len(reservoir.state)} nodes | "
                      f"history signal {reservoir.signal():+.4f} | "
                      f"queued events: {', '.join(sorted(reservoir.pending)) or 'none'}")
            elif name.casefold() == "/scope":
                option = argument.strip().casefold()
                if option == "browser":
                    show_scope()
                elif option in ("", "all"):
                    scope_agent = None
                    select_terminal("scope")
                else:
                    known = next((record["agent_name"] for record in reversed(scope.samples)
                                  if record["agent_name"].casefold() == option), None)
                    if known:
                        scope_agent = known
                        select_terminal("scope")
                    else:
                        print("Use /scope all, /scope followed by a Lonk name, or /scope browser.")
            elif command == "/weights":
                print(telemetry.weights_report())
            elif name.casefold() == "/stim" or command == "/drift":
                if lonk is None:
                    print("There is no living Lonk to measure.")
                    continue
                values = persona(lonk, xembra)
                if command == "/drift":
                    print(telemetry.report(world.tick, values))
                elif argument.strip().lower() == "stop":
                    print(telemetry.stop(world.tick, values))
                else:
                    print(telemetry.begin(argument, world.tick, values))
            elif command == "/learning":
                print(f"Echoes avoided: {dialogue.echoes_avoided} | Reply preferences: {dialogue.scores}")
            elif command == "/code":
                print(dialogue.policy_source.rstrip())
                print(f"Generated policy history: {history}")
            elif name.casefold() == "/good" or command == "/retry":
                print(dialogue.feedback(helpful=name.casefold() == "/good"))
            elif command == "/xembra":
                state = xembra.get_creature_state()
                print(f"XEMBRA | mood {state['mood']} | energy {state['energy']:.1f} | "
                      f"curiosity {state['curiosity']:.1f} | memories {state['memory_count']}")
                print(f"Relationship {state['relationship']:.2f} | attachment {state['attachment']:.2f}")
                print(f"Goals: {state['goals']}")
                if state["response"]["style"]:
                    print(f"Reply style: {state['response']['style']}")
                if state["last_thought"]:
                    print(f"Inner thought: {state['last_thought']}")
            elif command.startswith("/") and command not in {"/state", "/memory"}:
                print("Commands: /state /memory /brain /xembra /learning /code /good /retry /tts on /tts off /save /quit")
                print("Reference tools: /library /ask /wiki /remember /watch /at")
                print("Experiment tools: /map /items /scope /weights /stim <label> /drift /stim stop")
            elif lonk is None:
                print("Jarvis is no longer alive in this world.")
            elif command == "/state":
                print(f"Tick {world.tick} | {lonk.name} | {lonk.health}/{lonk.max_health} HP")
                print(lonk.get_xembra_state())
                print(lonk.emotion)
            elif command == "/memory":
                for event in lonk.memory["events"][-5:]:
                    print(f"{event['speaker']}: {event['message']}")
                if not lonk.memory["events"]:
                    print("No recent memories.")
            elif not message:
                tick_once()
            else:
                previous_arousal = float(lonk.state[2])
                previous_words = len(lonk.knowledge)
                introspection_query = lonk.introspection.query(message, dialogue.last_reply)
                if introspection_query:
                    style = None
                else:
                    with lonk.introspection.observe("talking with you"):
                        lonk.hear("Player", message, is_player=True)
                        world.reservoir_for(lonk).pulse("chat")
                        style = share_turn(xembra, lonk, message)
                response = dialogue.reply(lonk, message, engine.TERRITORIES, style=style)
                if duet:
                    duet.viewer_motif(lonk, message)
                dialogue.note_mood(lonk, previous_arousal, len(lonk.knowledge) > previous_words)
                world.narrate(f"{lonk.name}: {response}")
                scope.sample(world, lonk, xembra, "chat")
                if telemetry.exposure:
                    telemetry.sample(world.tick, "chat", persona(lonk, xembra))
                if voice is not None:
                    spoken, _ = world._speech_text(response)
                    pitch = max(-4, min(4, round(lonk.state[3] * 4)))
                    rate = max(-3, min(3, round((lonk.state[2] - 0.5) * 6)))
                    try:
                        voice.Speak(
                            f'<rate speed="{rate}"><pitch middle="{pitch}">'
                            f'{escape(spoken)}</pitch></rate>',
                            SAPI_ASYNC_XML,
                        )
                    except Exception as error:
                        print(f"Voice stopped: {error}")
                        voice = None
    except (EOFError, KeyboardInterrupt):
        print()
    finally:
        world._stop_youtube()
        if duet and duet.audio:
            duet.audio.close()
        if use_exit_policy:
            for agent in world.lonks:
                world.exit_policy.finish(agent, "session ended")
        scope.close()
        if telemetry.exposure and lonk is not None:
            telemetry.stop(world.tick, persona(lonk, xembra))
        if voice is not None:
            voice.Speak("", SAPI_PURGE_ASYNC)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    population_mode = parser.add_mutually_exclusive_group()
    population_mode.add_argument("--flock", action="store_true", help="Start a separate five-Lonk world.")
    population_mode.add_argument("--duo", action="store_true", help="Start Jarvis and Plink with their own save and Spinor Scope.")
    parser.add_argument("--scope", action="store_true", help="Open the live oscilloscope at startup.")
    parser.add_argument("--auto", type=int, default=0, help="Run this many startup ticks, up to 120.")
    parser.add_argument("--continuous", action="store_true", help="Keep ticking while waiting for input.")
    parser.add_argument("--tick-seconds", type=float, help="Seconds between ticks (duo defaults to 4).")
    parser.add_argument("--exit-policy", action="store_true", help="Use frozen item and encounter values to choose exits.")
    parser.add_argument("--exit-temperature", type=float, default=0.05, help="Softmax temperature, or zero for deterministic choices.")
    args = parser.parse_args()
    if not 0 <= args.auto <= 120:
        parser.error("--auto must be between 0 and 120.")
    if not 0 <= args.exit_temperature < float("inf"):
        parser.error("--exit-temperature must be finite and nonnegative.")
    if args.tick_seconds is not None and not 0 < args.tick_seconds < float("inf"):
        parser.error("--tick-seconds must be positive and finite.")
    with redirect_stdout(engine.enable_colors(sys.stdout)):
        session_save = (SAVE_FILE.with_name("jarvis-duo") / "duo-save.json" if args.duo else
                        SAVE_FILE.with_name("jarvis-flock") / "flock-save.json" if args.flock else None)
        run(2 if args.duo else 5 if args.flock else 1, session_save, args.scope, args.auto, args.continuous,
            args.exit_policy, args.exit_temperature, args.tick_seconds)
