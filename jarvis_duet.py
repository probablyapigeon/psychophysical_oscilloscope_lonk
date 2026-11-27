"""Convert duo activity into note and pitch-spline events."""

import re


class Duet:
    CHORDS = ((48, 55, 62), (50, 57, 65), (45, 52, 60),
              (53, 60, 67), (47, 54, 62), (52, 59, 67))
    SCALE = (0, 2, 4, 7, 9)
    WORD = re.compile(r"sing\s+([\w-]{1,24})[.!?]?", re.I)

    def __init__(self, scope, saved_motifs=None):
        self.scope = scope
        self.motifs = dict(saved_motifs or {})
        self.rooms = {}
        self.last_exchange = {}
        self.exchanges = {}
        self.audio = None

    def play(self, agent, kind, *, offsets=None, label=None, delay=0):
        world = agent.world
        voice = next((i for i, member in enumerate(world.lonks) if member is agent), 0) % 2
        rooms = list(world.civilization.rooms)
        room = rooms.index(agent.territory) if agent.territory in rooms else 0
        chord = self.CHORDS[room % len(self.CHORDS)]
        if offsets is None:
            notes = chord if kind == "room" else (chord[1],)
        else:
            notes = tuple(chord[0] + offset for offset in offsets)
        event = self.scope.music_event(
            agent=agent.name, voice=voice, room=agent.territory, kind=kind,
            notes=[note + 5 * voice for note in notes], bend=round(2 * float(agent.state[2]), 3),
            label=label, delay=delay,
        )
        if self.audio:
            self.audio.play(event)

    def sample(self, agent):
        key = agent.semantic_id
        moved = self.rooms.get(key) != agent.territory
        self.rooms[key] = agent.territory
        self.play(agent, "room" if moved else "pulse")

    def hear(self, agent, speaker):
        if speaker is agent or not any(speaker is member for member in agent.world.lonks):
            return
        key = (speaker.semantic_id, agent.semantic_id)
        tick = agent.world.tick
        if self.last_exchange.get(key) == tick:
            return
        self.last_exchange[key] = tick
        count = self.exchanges.get(agent.semantic_id, 0) + 1
        self.exchanges[agent.semantic_id] = count
        self.play(speaker, "call", offsets=(0, 4, 7))
        if agent.semantic_id in self.motifs and count % 3 == 0:
            self.recall(agent, delay=0.58)
        else:
            self.play(agent, "answer", offsets=(7, 4, 2), delay=0.58)

    def viewer_motif(self, agent, text):
        match = self.WORD.fullmatch(text.strip())
        if not match:
            return
        word = match[1]
        notes = [self.SCALE[ord(letter) % len(self.SCALE)] for letter in word.casefold()[:8]]
        self.motifs[agent.semantic_id] = {"word": word, "notes": notes}
        self.play(agent, "viewer", offsets=notes, label=word)

    def recall(self, agent, delay=0):
        motif = self.motifs.get(agent.semantic_id)
        if motif:
            self.play(agent, "recall", offsets=motif["notes"], label=motif["word"], delay=delay)
        return bool(motif)
