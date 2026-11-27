"""Per-Lonk observations of state changes and their recorded inputs."""

from collections import deque
from contextlib import contextmanager
import re


class Introspection:
    SIGNALS = {"arousal": "arousal", "valence": "valence", "anxiety": "anxiety",
               "theta": "theta", "reservoir": "reservoir"}

    def __init__(self, agent, moods, emit, history=()):
        self.agent = agent
        self.moods = moods
        self.emit = emit
        self.history = deque(history, maxlen=48)
        self.operation = None
        self.previous = self.snapshot()

    def snapshot(self):
        agent = self.agent
        state = agent.state
        brain = agent.world.reservoir_for(agent)
        arousal, valence = float(state[2]), float(state[3])
        mood = min(self.moods, key=lambda key: abs(self.moods[key]["arousal"] - arousal)
                   + abs(self.moods[key]["valence"] - valence))
        return {"mood": mood, "theta": float(state[1]), "arousal": arousal, "valence": valence,
                "anxiety": float(agent.emotion["anxiety"]), "reservoir": float(brain.signal())}

    def record(self, before, after, event, inputs=(), isolated=True):
        self.previous = after
        if before == after:
            return
        entry = {"tick": self.agent.world.tick, "event": event, "before": before, "after": after,
                 "inputs": sorted(inputs), "isolated": isolated}
        self.history.append(entry)
        self.emit(entry)

    def sync(self):
        self.record(self.previous, self.snapshot(), "between recorded events", isolated=False)

    @contextmanager
    def observe(self, event):
        if self.operation is not None:
            yield
            return
        self.sync()
        before = self.previous
        inputs = self.operation = set()
        try:
            yield
        finally:
            self.operation = None
            self.record(before, self.snapshot(), event, inputs)

    def note_experience(self, valence, learning, trauma, comfort):
        self.operation.update(label for amount, label in (
            (valence, "positive feedback" if valence > 0 else "negative feedback"),
            (learning, "learning something new"), (trauma, "trauma"), (comfort, "comfort"),
        ) if amount)

    @staticmethod
    def query(text, previous=None):
        text = re.sub(r"^(?:i mean|okay|so)[, ]+", "", text.casefold().strip(" .!?"))
        if text == "why" and (previous or "").startswith("I feel "):
            return "why"
        if re.fullmatch(r"(?:what do you feel|how (?:do you feel|are you feeling|are you))(?: right now)?", text):
            return "mood"
        if re.fullmatch(r"(?:read|check|show me) your (?:internal )?scope|what is your (?:arousal|valence|anxiety|theta|reservoir)", text):
            return "scope"
        if re.fullmatch(r"what changed(?: (?:for you|inside you|in your mood|in you))?", text):
            return "change"
        if re.fullmatch(r"(?:why (?:do|did) you feel(?: .+)?|what made you feel(?: .+)?|why are you feeling .+)", text):
            return "why"
        return None

    def reply(self, query, question=""):
        self.sync()
        current = self.previous
        if query == "mood":
            return f"I feel {current['mood']}."
        if query == "scope":
            readings = ", ".join(f"{name} {current[key]:.3f}" for key, name in self.SIGNALS.items())
            return f"I feel {current['mood']}. My scope reads {readings}."
        requested = re.search(r"(?:feel|feeling) (.+?)[.!?]*$", question.casefold().strip())
        mood = requested[1] if requested and requested[1] in self.moods else current["mood"]
        entries = reversed(self.history)
        entry = next((item for item in entries if item["before"]["mood"] != item["after"]["mood"]
                      and item["after"]["mood"] == mood), None) if query == "why" else next(
            (item for item in entries if any(abs(item["after"][key] - item["before"][key]) >= .001
                                             for key in ("arousal", "valence", "anxiety"))), None)
        if entry is None:
            return (f"I do not have a recorded change that explains feeling {mood}."
                    if query == "why" else "I have not recorded a change in my mood signals yet.")
        before, after = entry["before"], entry["after"]
        changes = [f"{key} went from {before[key]:.3f} to {after[key]:.3f}"
                   for key in ("arousal", "valence", "anxiety") if abs(after[key] - before[key]) >= .001]
        if not changes:
            changes = ["my mood label changed near a classification boundary"]
        change = ". ".join(phrase.capitalize() for phrase in changes)
        if not entry["isolated"]:
            return f"I noticed a change between recorded events. {change}. I could not isolate what caused it."
        inputs = f" I recorded {', '.join(entry['inputs'])} during it." if entry["inputs"] else ""
        mood = f" My mood went from {before['mood']} to {after['mood']}." if before["mood"] != after["mood"] else ""
        return f"During {entry['event']}, {change[0].lower() + change[1:]}.{mood}{inputs}"
