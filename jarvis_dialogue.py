"""Grounded replies and small, inspectable adjustments for solo Jarvis."""

import re
from uuid import uuid4

STRATEGIES = ("ask", "reflect", "native", "grounded")
MOOD_WHY = re.compile(r"\b(?:why (?:do|did) you feel|what made you feel)\b")
LAUGHTER = re.compile(r"(?:\W|\b(?:lol+|lmao|x+d+|(?:ha){2,}|(?:he){2,}|(?:he){2,}h)\b)+", re.I)
QUESTION = re.compile(r"\b(?:what(?:'s| is) it like|describe|tell me about|where are you)\b")


MOOD_STYLES = {
    "connection": ("I'm feeling {mood} right now.", "With you here, I can say it plainly. I feel {mood}."),
    "explore": ("I feel {mood}. I wonder where that takes me next.", "Right now I'm {mood}. What should we try?"),
    "reflect": ("Let me check in with myself. I feel {mood}.", "The feeling I keep coming back to is {mood}."),
    "rest": ("I'll keep it simple. I feel {mood}.", "Right now, just {mood}."),
    "play": ("Little mood report from the void. I'm feeling {mood}.", "My little mood meter says I'm {mood}."),
    "support": ("I'm listening. I'm feeling {mood} right now.", "We can take it slowly. I feel {mood}."),
}

ROOM_STYLES = {
    "connection": ("Come look with me. {place}", "I'll share what I've got. {place}"),
    "explore": ("{place} Want to look around?", "Let's see what else we can notice. {place}"),
    "reflect": ("One detail stands out to me. {place}", "{place} That's the detail I'd put in the notebook."),
    "rest": ("{place}", "The short version is this. {place}"),
    "play": ("Tiny goblin field report incoming. {place}", "{place} That's your dose of Lonk geography."),
    "support": ("{place}", "Let's start with where we are. {place}"),
}
MOOD_LINE = re.compile(r"^(?:I'm listening\. Right now )?I feel ([^.!?]+)\.$", re.I)


def style_mood(reply, style, variant):
    greeting = "Hello, Player. "
    has_greeting = reply.startswith(greeting)
    body = reply[len(greeting):] if has_greeting else reply
    match = MOOD_LINE.fullmatch(body)
    if not match or style not in MOOD_STYLES:
        return reply
    phrased = MOOD_STYLES[style][variant].format(mood=match[1])
    return ("Hey, Player. " if has_greeting else "") + phrased


def style_room(name, description, current_room, style, variant):
    location = f"I'm in {current_room}."
    if description is None:
        return location
    place = f'The field notes for {name} say "{description}".'
    if current_room == name:
        place = f'{location} The field notes say "{description}".'
    template = ROOM_STYLES.get(style, ("{place}", "{place}"))[variant]
    reply = template.format(place=place)
    return reply if current_room == name else f"{reply} {location}"


def build_policy(scores, revision):
    """Compile only fixed Python syntax and the two permitted reply choices."""
    choices = ("ask", "reflect")
    question = max(choices, key=scores.get)
    statement = max(choices if scores["native"] < 0 else choices[::-1], key=scores.get)
    name = f"choose_fallback_{revision}"
    source = (
        f"# Learned reply scores: {scores!r}\n"
        f"def {name}(is_question):\n"
        f"    return {question!r} if is_question else {statement!r}\n"
    )
    namespace = {"__builtins__": {}}
    exec(compile(source, f"<Jarvis policy {revision}>", "exec"), namespace)
    policy = namespace[name]
    if (policy(True), policy(False)) != (question, statement):
        raise ValueError("Generated policy failed validation.")
    return source, policy


class JarvisDialogue:
    def __init__(self, learned=None, history=None):
        learned = learned or {}
        saved_scores = learned.get("scores", {})
        self.scores = {
            key: max(-5, min(5, value)) if type(value := saved_scores.get(key)) is int else 0
            for key in STRATEGIES
        }
        revision = learned.get("policy_revision")
        self.revision = revision if isinstance(revision, str) and re.fullmatch(r"[0-9a-f]{12}", revision) else "baseline"
        self.history = history
        self.policy_source, self.choose_fallback = build_policy(self.scores, self.revision)
        self.echoes_avoided = learned.get("echoes_avoided", 0)
        self.last_strategy = None
        self.last_reply = None
        self.mood_cause = None
        self.style_uses = {}

    def snapshot(self):
        return {
            "scores": self.scores.copy(),
            "echoes_avoided": self.echoes_avoided,
            "policy_revision": self.revision,
        }

    def feedback(self, helpful):
        if self.last_strategy not in self.scores:
            return "There is no new reply to rate yet."
        key = self.last_strategy
        scores = self.scores.copy()
        scores[key] = max(-5, min(5, scores[key] + (1 if helpful else -1)))
        revision = uuid4().hex[:12]
        source, policy = build_policy(scores, revision)
        if self.history is not None:
            try:
                with self.history.open("ab") as stream:
                    stream.write(("\n" + source).encode("utf-8"))
            except OSError as error:
                return f"Could not write the new policy. The current policy is still active. {error}"
        self.scores = scores
        self.revision = revision
        self.policy_source = source
        self.choose_fallback = policy
        self.last_strategy = None
        return f"Learned from your feedback. Active Python policy: {policy.__name__}. Reply preferences: {self.scores}"

    def note_mood(self, lonk, previous_arousal, new_words):
        if new_words and lonk.state[2] > previous_arousal + 0.01:
            self.mood_cause = (lonk.get_xembra_state(), "Learning new words raised my arousal.")

    def reply(self, lonk, message, territory_definitions, style=None):
        turn = self.style_uses.get(style, 0)
        variant = turn % 2
        if style in MOOD_STYLES:
            self.style_uses[style] = turn + 1
        response = self._reply(lonk, message, territory_definitions, style, variant)
        self.last_reply = response
        return style_mood(response, style, variant)

    def _reply(self, lonk, message, territory_definitions, style, variant):
        observer = getattr(lonk, "introspection", None)
        query = observer.query(message, self.last_reply) if observer else None
        if query:
            self.last_strategy = "grounded"
            return observer.reply(query, message)
        definition = re.fullmatch(r"([\w-]+) means (.+)", message, re.I)
        native_input = f"{definition[1]} is {definition[2]}" if definition else message
        natural = lonk.respond_to_player(native_input)
        self.last_strategy = "grounded"
        lower = message.casefold().replace(chr(8217), "'")
        if MOOD_WHY.search(lower) or (
            lower.rstrip("?! .") == "why" and (self.last_reply or "").startswith("I feel ")
        ):
            if self.mood_cause:
                mood, cause = self.mood_cause
                return f"When I felt {mood}, {cause[0].lower() + cause[1:]}"
            return "I can tell you how I feel, but I haven't tracked what changed it yet."
        if LAUGHTER.fullmatch(lower.removeprefix("omg ").lstrip()):
            return "Hehe. I'm here with you." if self.last_reply != "Hehe. I'm here with you." else "That made me smile."
        if definition:
            return f"I'll remember that {definition[1]} means {definition[2].rstrip('.!?')}."
        if QUESTION.search(lower):
            for place in territory_definitions:
                name = place["name"]
                match = re.search(r"\b" + re.escape(name.casefold().removeprefix("the ")) + r"\b", lower)
                if match:
                    return style_room(name, place["description"], lonk.territory, style, variant)
            if "where are you" in lower or re.search(r"\b(?:there|here)\b", lower):
                for place in territory_definitions:
                    if place["name"] == lonk.territory:
                        return style_room(lonk.territory, place["description"], lonk.territory, style, variant)
                return style_room(lonk.territory, None, lonk.territory, style, variant)
            return "Which place do you mean? Name a room and I can tell you about it."

        # The native dialogue decorates replies with learned exclamations.
        # Suppress a lead-in when it copies a run of words from this input.
        words = re.findall(r"\w+", lower)
        parts = natural.split("! ")
        phrases = getattr(lonk, "wordplay_state", {}).get("phrases", {})
        while len(parts) > 1 and (
            parts[0].casefold().strip() in phrases or self._copies_input(parts[0], words)
        ):
            parts.pop(0)
            self.echoes_avoided += 1
        reply = "! ".join(parts)
        repeated_mood = reply == self.last_reply and reply.startswith("I feel ")
        if reply == "Knock knock." or (not self._copies_input(reply, words) and not repeated_mood):
            self.last_strategy = "native"
            return reply

        self.echoes_avoided += 1
        self.last_strategy = self.choose_fallback(message.endswith("?"))
        if self.last_strategy == "ask":
            return "I'm not sure what you mean yet. Can you tell me a little more?"
        return f"I'm listening. Right now I feel {lonk.get_xembra_state()}."

    @staticmethod
    def _copies_input(reply, words):
        lead = re.findall(r"\w+", reply.casefold())
        count = min(5, len(lead))
        if count < 2:
            return False
        return any(words[index:index + count] == lead[:count]
                   for index in range(len(words) - count + 1))
