"""Terminal panels and native stereo playback for the Lonk duet."""

import numpy as np


def sparkline(values, low, high):
    levels = "▁▂▃▄▅▆▇█"
    return ''.join(levels[max(0, min(7, round(7 * (value - low) / (high - low))))]
                   for value in values)


def phase_lines(values, width, height=4):
    changes = [right - left for left, right in zip(values, values[1:])]
    scale = max(0.01, *(abs(change) for change in changes)) if changes else 0.01
    grid = [['·' if y == height // 2 else ' ' for _ in range(width)] for y in range(height)]
    for index, (value, change) in enumerate(zip(values[1:], changes)):
        x = max(0, min(width - 1, round(value * (width - 1))))
        y = max(0, min(height - 1, round((1 - change / scale) * (height - 1) / 2)))
        grid[y][x] = '◆' if index == len(changes) - 1 else '•'
    return [f"Valence vs. Δvalence  ±{scale:.3f} per sample"] + [''.join(row) for row in grid]


def scope_panel(scope, width, height, selected=None):
    histories = {}
    for record in scope.samples:
        if record["kind"] in ("start", "world_tick", "chat"):
            histories.setdefault(record["agent_id"], []).append(record)
    width = max(8, min(48, width - 25))
    lines = []
    for history in histories.values():
        row = history[-1]
        if selected and row["agent_name"] != selected:
            continue
        latest = history[-width:]
        lines.append(f'{row["agent_name"]} · {row["room_id"]}')
        for label, key, low, high in (
            ("Theta", "theta", 0, 1), ("Arousal", "arousal", 0, 1), ("Valence", "valence", 0, 1),
            ("Reservoir", "reservoir", -1, 1),
        ):
            trace = sparkline([sample[key] for sample in latest], low, high)
            lines.append(f'{label:<10} {row[key]:+0.3f}  {trace}')
        if selected and height >= 18:
            lines.extend(phase_lines([sample["valence"] for sample in latest], width))
    return lines or ["Waiting for Lonk samples."]


def duet_panel(scope, audio_active, height):
    lines = ["Audio on" if audio_active else "Audio muted"]
    for event in list(scope.music)[-max(2, min(7, height - 11)):]:
        note_names = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
        notes = ' '.join(f'{note_names[note % 12]}{note // 12 - 1}' for note in event['notes'])
        label = f" ({event['label']})" if event['label'] else ""
        lines.append(f"{event['agent']} · {event['kind']}{label} · {notes} · bend {event['bend']:.2f} st")
    return lines


def render_phrase(event, rate):
    """Render overlapping notes and independently curved pitches into stereo PCM."""
    chord = event["kind"] == "room"
    duration = 1.65 if chord else 0.62
    step = 0 if chord else 0.18
    delay = event["delay"]
    notes = event["notes"]
    samples = int(rate * (delay + step * (len(notes) - 1) + duration)) + 1
    signal = np.zeros(samples)
    time = np.arange(int(duration * rate)) / rate
    progress = time / duration
    u = np.where(progress < 0.45, progress / 0.45, (progress - 0.45) / 0.55)
    ease = u * u * (3 - 2 * u)
    bend = event["bend"] * (-1 if event["voice"] else 1)
    bend = bend * np.where(progress < 0.45, ease, 1 - 0.75 * ease)
    envelope = np.minimum(1, time / 0.07) * np.minimum(1, (duration - time) / 0.23)
    lead = event["kind"] in ("viewer", "recall")
    for index, note in enumerate(notes):
        frequency = 440 * 2 ** ((note + bend - 69) / 12)
        phase = np.cumsum(frequency) * (2 * np.pi / rate)
        if event["voice"]:
            wave = np.sin(phase) + 0.24 * np.sin(2 * phase) + 0.09 * np.sin(4 * phase)
        else:
            wave = np.sin(phase) + 0.32 * np.sin(2 * phase) + 0.17 * np.sin(3 * phase)
        start = int(rate * (delay + step * index))
        signal[start:start + len(time)] += wave * envelope * (0.23 if lead else 0.12)
    pan = (0.55, 0.9) if event["voice"] else (0.9, 0.55)
    return np.asarray(np.clip(signal[:, None] * pan, -1, 1) * 32767, dtype=np.int16)


class TerminalAudio:
    def __init__(self):
        from pygame import mixer, sndarray

        mixer.init(frequency=44100, size=-16, channels=2)
        self.mixer = mixer
        self.sndarray = sndarray
        self.rate, sample_size, channels = mixer.get_init()
        if (sample_size, channels) != (-16, 2):
            raise RuntimeError("The terminal duet requires a stereo 16-bit audio device.")
        mixer.set_num_channels(max(16, mixer.get_num_channels()))

    def play(self, event):
        self.sndarray.make_sound(render_phrase(event, self.rate)).play()

    def close(self):
        self.mixer.quit()
