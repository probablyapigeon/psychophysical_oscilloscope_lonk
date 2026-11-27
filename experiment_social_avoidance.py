"""Measure the native first-exit choice in a matched two-room assay."""

import argparse
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from math import exp
import random
from statistics import mean

import numpy as np

from run_jarvis import JarvisWorld, engine

MOODS = ("xenoshy", "xenic")
ITEM_REWARD = 0.025
TEMPERATURE = 0.05


def measure(seed_count=100):
    random.seed(0)
    np.random.seed(0)
    with redirect_stdout(StringIO()):
        world = JarvisWorld(num_lonks=0)
        probe = engine.Lonk(name="Probe", world=world, _loading=True)
        stranger = engine.Lonk(name="Stranger", world=world, _loading=True)
    civ = world.civilization
    start, left, right = list(civ.rooms)[:3]
    civ.edges = {start: [left, right], left: [start], right: [start]}
    for room in (left, right):
        civ.rooms[room].update(level=0, shrines=[])
    probe.faction = None
    results = {}
    for mood in ("xenoshy", "xenic"):
        state = engine.XEMBRA_EMOTIONS[mood]
        probe.state[2:4] = [state["arousal"], state["valence"]]
        assert probe.get_xembra_state() == mood
        for present in (False, True):
            world.lonks = [probe, stranger] if present else [probe]
            for premium in (0, 1, 4, 16):
                destinations = []
                for target, alternative in ((left, right), (right, left)):
                    stranger.territory = target
                    civ.rooms[target]["dropped"] = [{"name": "Test Pebble", "value": 1 + premium}]
                    civ.rooms[alternative]["dropped"] = [{"name": "Plain Pebble", "value": 1}]
                    for seed in range(seed_count):
                        random.seed(seed)
                        probe.territory = start
                        with redirect_stdout(StringIO()):
                            probe.wander()
                        assert probe.territory in (left, right)
                        destinations.append(probe.territory == target)
                results[mood, present, premium] = destinations
    return results


def encounter_rewards(mood, known):
    # Match the starting temperament and all random draws across conditions.
    random.seed(0)
    np.random.seed(0)
    probe = engine.Lonk(name="Probe", _loading=True)
    state = engine.XEMBRA_EMOTIONS[mood]
    probe.state[2:4] = [state["arousal"], state["valence"]]
    assert probe.get_xembra_state() == mood
    probe.knowledge.update(("friend", "idiot"))
    probe.vocabulary.update({"friend": 1, "idiot": 1})
    speaker = "Training Lonk"
    if known:
        probe.relationships[speaker] = 5
    probe.update_vitals()
    probe.brain.reward_system.calculate_reward(probe)
    rewards = []
    for word in ("friend", "idiot"):
        random.seed(1)
        np.random.seed(1)
        trial = deepcopy(probe)
        trial.hear(speaker, word)
        assert trial.state[2] == probe.state[2]
        trial.update_vitals()
        rewards.append(trial.brain.reward_system.calculate_reward(trial))
    return rewards


def route_episode(world, probe, routes, index, values, speaker, message, encounter_probe=None,
                  anxiety_gain=1.0):
    """Execute the selected branch and return its undiscounted episode reward."""
    civ = world.civilization
    route = routes[index]
    goal = route[-1]
    item = {"name": "Route pebble", "value": values[index]}
    probe.territory = routes[index][0]
    probe.items.clear()
    probe.inventory.clear()
    civ.rooms[goal]["dropped"] = [item]
    with redirect_stdout(StringIO()):
        for room in route[1:]:
            assert civ.act(probe, "seek_item", None, {"room": goal, **item})["success"]
            assert probe.territory == room
        assert civ.act(probe, "take", None, item)["success"]
    assert probe.inventory == [item["name"]]
    reward = ITEM_REWARD * (item["value"] - (len(route) - 1))
    if encounter_probe is None:
        return reward
    encounter_probe.territory = goal
    anxiety_before = encounter_probe.emotion["anxiety"]
    starting_mood = encounter_probe.get_xembra_state()
    encounter_probe.hear(speaker, message)
    if anxiety_gain != 1.0 and message == "idiot" and starting_mood == "xenoshy":
        anxiety = encounter_probe.emotion["anxiety"]
        encounter_probe.emotion["anxiety"] = min(100, anxiety_before + anxiety_gain * (anxiety - anxiety_before))
    encounter_probe.update_vitals()
    return reward + encounter_probe.brain.reward_system.calculate_reward(encounter_probe)


def online_navigation_sweep(anxiety_gain=1.0, regimes=(("asymmetric", 0.8), ("equal odds", 0.2)),
                            moods=MOODS):
    """Fit shared exit weights from chosen routes, then evaluate held-out graphs."""
    with redirect_stdout(StringIO()):
        world = JarvisWorld(num_lonks=0)
        probe = engine.Lonk(name="Online navigation probe", world=world, _loading=True)
    civ = world.civilization
    template = next(iter(civ.rooms.values()))
    training_rooms = [f"Training room {index}" for index in range(8)]
    test_rooms = [f"Test room {index}" for index in range(10)]
    for room in training_rooms + test_rooms:
        civ.rooms[room] = dict(template, level=0, shrines=[], dropped=[])

    def graph(order, detour, extra_base=0):
        start, first, second, third, fourth, *tail = order
        routes = ([start, first, *tail[:extra_base], second],
                  [start, third, *tail[extra_base:2 * extra_base + detour], fourth])
        assert len(routes[1]) - len(routes[0]) == detour
        civ.edges = {start: [first, third]}
        for route in routes:
            for current, successor in zip(route[1:-1], route[2:]):
                civ.edges[current] = [successor]
        return routes

    def features(routes, values, occupants, familiar):
        return np.array([
            [value, len(route) - 1, occupant not in familiar, occupant in familiar]
            for route, value, occupant in zip(routes, values, occupants)
        ], dtype=float)

    print("Online training | mood | held-out detour | learned PSE | social choices at +8 / 1000")
    for regime, odds in regimes:
        for mood in moods:
            rng = random.Random(73)
            encounter_starts = []
            for known in (False, True):
                random.seed(0)
                np.random.seed(0)
                encounter_probe = engine.Lonk(name="Encounter probe", _loading=True)
                state = engine.XEMBRA_EMOTIONS[mood]
                encounter_probe.state[2:4] = [state["arousal"], state["valence"]]
                encounter_probe.knowledge.update(("friend", "idiot"))
                encounter_probe.vocabulary.update({"friend": 1, "idiot": 1})
                if known:
                    encounter_probe.relationships["Training familiar"] = 5
                encounter_probe.update_vitals()
                assert encounter_probe.get_xembra_state() == mood
                encounter_probe.brain.reward_system.calculate_reward(encounter_probe)
                encounter_starts.append(encounter_probe)
            # Recursive least squares updates only from the completed chosen route.
            weights = np.zeros(4)
            covariance = np.eye(4) * 100
            for _ in range(12000):
                detour = rng.randrange(2)
                routes = graph(training_rooms, detour)
                occupants = ("Training stranger", "Training familiar")
                values = [rng.randint(1, 17), rng.randint(1, 17)]
                candidates = features(routes, values, occupants, {"Training familiar"})
                if rng.random() < 0.5:
                    routes, values, candidates, occupants = routes[::-1], values[::-1], candidates[::-1], occupants[::-1]
                index = rng.randrange(2) if rng.random() < 0.3 else int(np.argmax(candidates @ weights))
                x = candidates[index]
                known = int(x[3])
                hostile = rng.random() < (0.2 if known else odds)
                random.seed(1)
                np.random.seed(1)
                outcome = route_episode(world, probe, routes, index, values, occupants[index],
                                        "idiot" if hostile else "friend", deepcopy(encounter_starts[known]),
                                        anxiety_gain=anxiety_gain)
                gain = covariance @ x
                gain /= 1 + x @ gain
                weights += gain * (outcome - x @ weights)
                covariance -= np.outer(gain, x @ covariance)
            print(f"Frozen exit weights | {regime} | {mood} | {weights.tolist()}", flush=True)
            for detour in range(4):
                routes = graph(test_rooms, detour, extra_base=1)
                occupants = ("New stranger", "New familiar")
                candidates = features(routes, [1, 1], occupants, {"New familiar"})
                threshold = float((candidates[1] - candidates[0]) @ weights / weights[0])
                candidates[0, 0] += 8
                probability = 1 / (1 + exp(float((candidates[1] - candidates[0]) @ weights) / TEMPERATURE))
                choices = 0
                for seed in range(1000):
                    index = int(random.Random(10000 + seed).random() >= probability)
                    route_episode(world, probe, routes, index, [9, 1], occupants[index], "friend")
                    choices += index == 0
                print(f"{regime} | {mood} | +{detour} | {threshold:.3f} | {choices}")


def frozen_sweep():
    random.seed(0)
    np.random.seed(0)
    encounter_draws = [random.Random(seed).random() for seed in range(1000)]
    # Pair these draws across all conditions so differences come from the policy.
    choice_draws = [random.Random(10000 + seed).random() for seed in range(1000)]
    print("Training | Mood | PSE (item units) | Social choices per 1000 at extra values 0, 1, 2, 4, 8, 16")
    for regime, stranger_hostility in (("asymmetric", 0.8), ("equal odds", 0.2)):
        for mood in MOODS:
            estimates = {}
            for known in (False, True):
                friendly, hostile = encounter_rewards(mood, known)
                odds = 0.2 if known else stranger_hostility
                estimates[known] = mean(hostile if draw < odds else friendly for draw in encounter_draws)
            # The frozen choice rule sees only familiarity and item value.
            # A new room or Lonk name has no entry in the learned estimates.
            cost = estimates[True] - estimates[False]
            counts = []
            for premium in (0, 1, 2, 4, 8, 16):
                social_probability = 1 / (1 + exp((cost - premium * ITEM_REWARD) / TEMPERATURE))
                counts.append(sum(draw < social_probability for draw in choice_draws))
            print(f"{regime} | {mood} | {cost / ITEM_REWARD:.3f} | {counts}")


def navigation_sweep():
    """Apply frozen values at the fork and execute the selected route in-engine."""
    encounter_draws = [random.Random(seed).random() for seed in range(1000)]
    choice_draws = [random.Random(10000 + seed).random() for seed in range(1000)]
    step_cost = ITEM_REWARD
    with redirect_stdout(StringIO()):
        world = JarvisWorld(num_lonks=0)
        probe = engine.Lonk(name="Navigation probe", world=world, _loading=True)
        stranger = engine.Lonk(name="Held-out Lonk", world=world, _loading=True)
    world.lonks = [probe, stranger]
    civ = world.civilization
    start, left, right, bend, social_goal, quiet_goal = list(civ.rooms)[:6]
    for room in (left, right, bend, social_goal, quiet_goal):
        civ.rooms[room].update(level=0, shrines=[])
    for regime, odds in (("asymmetric", 0.8), ("equal odds", 0.2)):
        for mood in MOODS:
            familiar = encounter_rewards(mood, True)
            unfamiliar = encounter_rewards(mood, False)
            cost = mean(familiar[draw < 0.2] - unfamiliar[draw < odds] for draw in encounter_draws)
            mood_state = engine.XEMBRA_EMOTIONS[mood]
            probe.state[2:4] = [mood_state["arousal"], mood_state["valence"]]
            assert probe.get_xembra_state() == mood
            for detour in (0, 1):
                # Extra travel is charged only for the longer quiet route.
                threshold = (cost - detour * step_cost) / ITEM_REWARD
                counts = []
                total_collected = 0
                for premium in (0, 1, 2, 4, 8, 16):
                    probability = 1 / (1 + exp((threshold - premium) * ITEM_REWARD / TEMPERATURE))
                    social_exits = 0
                    for index, draw in enumerate(choice_draws):
                        social_exit, quiet_exit = (left, right) if index % 2 == 0 else (right, left)
                        stranger.territory = social_exit
                        quiet_path = [quiet_exit, bend, quiet_goal] if detour else [quiet_exit, quiet_goal]
                        civ.edges = {start: [left, right], social_exit: [social_goal]}
                        civ.edges.update(zip(quiet_path, ([room] for room in quiet_path[1:])))
                        probe.territory = start
                        probe.items.clear()
                        probe.inventory.clear()
                        civ.rooms[social_goal]["dropped"] = [{"name": "Rich pebble", "value": 1 + premium}]
                        civ.rooms[quiet_goal]["dropped"] = [{"name": "Plain pebble", "value": 1}]
                        social = draw < probability
                        goal, item = (social_goal, "Rich pebble") if social else (quiet_goal, "Plain pebble")
                        target = {"room": goal, "name": item}
                        with redirect_stdout(StringIO()):
                            assert civ.act(probe, "seek_item", None, target)["success"]
                            first_exit = probe.territory
                            for _ in range(1 + (detour if not social else 0)):
                                assert civ.act(probe, "seek_item", None, target)["success"]
                            assert probe.territory == goal
                            assert civ.act(probe, "take", None, target)["success"]
                        assert probe.inventory == [item]
                        social_exits += first_exit == stranger.territory
                        total_collected += len(probe.items)
                    counts.append(social_exits)
                print(f"{regime} | {mood} | detour={detour} | PSE={threshold:.3f} | {counts} | collected={total_collected}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anxiety-gain-sweep", action="store_true",
                        help="Retrain and evaluate the matched xenoshy anxiety-gain conditions.")
    if parser.parse_args().anxiety_gain_sweep:
        for gain in (1.0, 1.25, 1.5, 2.0):
            print(f"Anxiety gain {gain:g}", flush=True)
            online_navigation_sweep(gain, regimes=(("asymmetric", 0.8),))
    else:
        print("Mood | stranger present | extra item value | target exit")
        for (mood, present, premium), trials in measure().items():
            print(f"{mood} | {present} | {premium} | {sum(trials)}/{len(trials)}")
        frozen_sweep()
        navigation_sweep()
        online_navigation_sweep()
