"""Four-way replay using a frozen Jarvis checkpoint and paired seeds."""

import argparse
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import json
import random

import numpy as np

from jarvis_introspection import Introspection
from jarvis_reservoir import Reservoir
from run_jarvis import JarvisWorld, engine


def run(checkpoint, seeds):
    saved = json.loads(checkpoint.read_text(encoding="utf-8-sig"))
    with redirect_stdout(StringIO()):
        world = JarvisWorld(num_lonks=0)
        world.load(checkpoint)
    jarvis = next(agent for agent in world.lonks if agent.name == "Jarvis" and agent.alive)
    reservoir_save = saved["jarvis_reservoirs"][jarvis.semantic_id]
    mode = reservoir_save["mode"]
    world.reservoirs = {jarvis.semantic_id: Reservoir(mode, reservoir_save)}
    world.attach_reservoir(jarvis)
    wired = jarvis.brain.get_state_vector
    link_enabled = True

    def state_vector(agent):
        state = wired(agent)
        if not link_enabled:
            state[31] = 0
        return state

    jarvis.brain.get_state_vector = state_vector
    observer = Introspection(jarvis, engine.XEMBRA_EMOTIONS, lambda entry: None)
    with observer.observe("receiving a replay gift"):
        jarvis.receive_gift("replay pebble")
    current_report, detailed_report = observer.reply("mood"), observer.reply("change")
    without_history = Introspection(jarvis, engine.XEMBRA_EMOTIONS, lambda entry: None)
    assert without_history.reply("mood") == current_report
    assert without_history.reply("change") != detailed_report

    conditions = (("full", True, detailed_report), ("reservoir input cut", False, detailed_report),
                  ("history access cut", True, without_history.reply("change")),
                  ("telemetry reporter", False, detailed_report))
    orders = (("chat", "travel"), ("travel", "chat"))
    contexts = [(room, delay) for room in world.civilization.rooms for delay in (0, 2, 5)]
    rows = {}
    max_signal = 0.0
    for name, link_enabled, report in conditions:
        identical_features = {}
        results = [[], []]
        distances = []
        for room, delay in contexts:
            signals = []
            probabilities = []
            for index, order in enumerate(orders):
                jarvis.territory = room
                brain = Reservoir(mode, reservoir_save)
                brain.pending.clear()
                world.reservoirs[jarvis.semantic_id] = brain
                for pulse in order:
                    brain.pulse(pulse)
                    brain.step()
                for _ in range(delay):
                    brain.step()
                signals.append(brain.signal())
                np.random.seed(0)
                state = state_vector(jarvis).copy()
                assert np.array_equal(identical_features.setdefault((room, delay), state[:31]), state[:31])
                _, logits = jarvis.brain.nn.forward(state)
                weights = np.exp(logits - np.max(logits))
                probabilities.append(weights / weights.sum())
                for seed in range(seeds):
                    random.seed(seed)
                    np.random.seed(seed)
                    action = jarvis.choose_action()
                    results[index].append(action["verb"] if isinstance(action, dict) else action)
            max_signal = max(max_signal, abs(signals[0] - signals[1]))
            distances.append(float(np.abs(probabilities[0] - probabilities[1]).sum() / 2))
        changed = sum(a != b for a, b in zip(*results))
        rows[name] = (changed, results)
        print(f"{name}: {changed}/{len(results[0])} paired next choices differed. "
              f"Mean/max neural probability distance: {np.mean(distances):.3e}/{max(distances):.3e}")
        print(f"  Current: {current_report}  Change report: {report}")
    assert rows["full"][1] == rows["history access cut"][1]
    assert rows["reservoir input cut"][1] == rows["telemetry reporter"][1]
    full, cut = rows["full"][1], rows["reservoir input cut"][1]
    cut_changes = sum(a != b for full_order, cut_order in zip(full, cut) for a, b in zip(full_order, cut_order))
    print(f"Cutting the reservoir input changed {cut_changes}/{sum(map(len, full))} matched choices.")
    print(f"Full policy choices per pulse order: {dict(Counter(full[0]))}")
    print(f"Saved tick {saved['tick']}, {jarvis.brain.nn.updates} updates, {mode}; "
          f"{len(contexts)} room/delay contexts. Max reservoir signal gap {max_signal:.6f}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, default=Path("jarvis-duo/duo-save.json"))
    parser.add_argument("--seeds", type=int, default=250)
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("--seeds must be positive")
    run(args.checkpoint, args.seeds)
