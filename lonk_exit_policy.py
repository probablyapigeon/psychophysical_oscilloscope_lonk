"""Optional frozen exit scoring and route telemetry."""

from collections import deque
from copy import copy
from math import exp
import random
from uuid import uuid4


class ExitPolicy:
    ITEM_REWARD = 0.025
    STEP_COST = 0.025
    # Asymmetric-hostility learner from experiment_social_avoidance.py.
    WEIGHTS = (0.025148070890422706, -0.02792826067261275,
               -0.07398723206554704, 0.13838494326948664)

    def __init__(self, emit, temperature=0.05):
        self.emit = emit
        self.temperature = temperature
        self.pending = {}

    def _candidate(self, civ, lonk, exit_room):
        queue = deque([[exit_room]])
        visited = {lonk.territory, exit_room}
        path, item = [exit_room], None
        while queue:
            branch = queue.popleft()
            room = branch[-1]
            items = civ.rooms[room]["dropped"]
            if items:
                path, item = branch, max(items, key=civ.price)
                break
            for neighbor in civ.edges.get(room, ()):
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append(branch + [neighbor])
        occupants = [other for other in civ.living() if other is not lonk and other.territory in path]
        stranger = any(other.name not in lonk.relationships for other in occupants)
        familiar = any(other.name in lonk.relationships for other in occupants)
        value = float(civ.price(item)) if item else 0.0
        features = (value, len(path), stranger, familiar)
        score = sum(weight * feature for weight, feature in zip(self.WEIGHTS, features))
        return dict(exit_room=exit_room, visible_item_val=value, est_steps=len(path),
                    stranger=stranger, familiar=familiar, pred_q=score), path, item

    def explore(self, lonk):
        civ = lonk.world.civilization
        key = lonk.semantic_id
        route = self.pending.get(key)
        if route is None:
            exits = sorted(set(civ.edges.get(lonk.territory, ())))
            if len(exits) < 2:
                return False
            options = [self._candidate(civ, lonk, exit_room) for exit_room in exits]
            best = max(option[0]["pred_q"] for option in options)
            if self.temperature:
                weights = [exp((option[0]["pred_q"] - best) / self.temperature) for option in options]
                chosen = random.choices(options, weights=weights)[0]
            else:
                chosen = next(option for option in options if option[0]["pred_q"] == best)
            candidate, path, item = chosen
            scores = sorted((option[0]["pred_q"] for option in options), reverse=True)
            score_gap = scores[0] - scores[1]
            route = dict(id=uuid4().hex, tick=lonk.world.tick, path=deque(path), item=item,
                         steps=0, room=lonk.territory, encounter=0.0, pickup=0.0,
                         occupants={other.semantic_id: other.territory for other in civ.living()
                                    if other is not lonk and other.territory in path})
            self.pending[key] = route
            self.emit("fork_decision", lonk, fork_decision_id=route["id"],
                      room_id=lonk.territory, starting_mood=lonk.get_xembra_state(),
                      score_gap=score_gap, high_conflict=score_gap <= 0.01,
                      candidates=[option[0] for option in options], chosen_exit=candidate["exit_room"])
        if not route["path"]:
            return True
        if lonk.territory != route["room"] or not civ.move(lonk, route["path"][0], "exit policy"):
            self.finish(lonk, "route changed")
            return True
        route["path"].popleft()
        route["steps"] += 1
        route["room"] = lonk.territory
        if not route["path"]:
            item = route["item"]
            if item is not None and item not in civ.rooms[lonk.territory]["dropped"]:
                self.finish(lonk, "item unavailable")
            elif item is not None:
                value = civ.price(item)
                taken = civ.act(lonk, "take", None, item)["success"]
                if taken:
                    route["pickup"] = value * self.ITEM_REWARD
                else:
                    self.finish(lonk, "pickup failed")
        return True

    def hear(self, lonk, receive, speaker, message, is_player=False):
        route = self.pending.get(lonk.semantic_id)
        if route is None:
            return receive(speaker, message, is_player)
        meter = copy(lonk.brain.reward_system)
        meter.last_emotion = meter.last_emotion.copy()
        meter.last_vitals = meter.last_vitals.copy()
        meter.calculate_reward(lonk)
        baseline = meter.calculate_reward(lonk)
        result = receive(speaker, message, is_player)
        route["encounter"] += meter.calculate_reward(lonk) - baseline
        speaker_id = getattr(speaker, "semantic_id", None)
        if route["occupants"].get(speaker_id) != lonk.territory:
            route["interruption"] = "unexpected message"
        return result

    def update(self, lonk):
        route = self.pending.get(lonk.semantic_id)
        if route is None:
            return
        if not lonk.alive or lonk.territory != route["room"]:
            self.finish(lonk, "died" if not lonk.alive else "route changed")
        else:
            path = [lonk.territory, *route["path"]]
            expected = {key: room for key, room in route["occupants"].items() if room in path}
            present = {other.semantic_id: other.territory for other in lonk.world.civilization.living()
                       if other is not lonk and other.territory in path}
            if expected != present:
                route.setdefault("interruption", "route occupancy changed")
            if not route["path"]:
                self.finish(lonk, route.get("interruption"))

    def finish(self, lonk, reason=None):
        route = self.pending.pop(lonk.semantic_id, None)
        if route is None:
            return
        travel = -route["steps"] * self.STEP_COST
        pickup, encounter = route["pickup"], route["encounter"]
        self.emit("fork_resolution", lonk, fork_decision_id=route["id"], room_id=lonk.territory,
                  outcome=dict(ticks_elapsed=lonk.world.tick - route["tick"],
                               actual_travel_cost=travel, pickup_reward=pickup,
                               encounter_reward=encounter, realized_return=travel + pickup + encounter,
                               interrupted=reason is not None, interruption_reason=reason))
