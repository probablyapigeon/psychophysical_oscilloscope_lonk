"""Local, structured measurements of Jarvis's learning and persona."""

from datetime import datetime, timezone
import json
from uuid import uuid4

import numpy as np

PARAMETERS = ("W1", "b1", "W2", "b2", "Wv", "bv")


def environment(lonk):
    return {
        "location": lonk.territory,
        "items": sorted(str(item.get("name", "item")) for item in lonk.items),
        "health": float(lonk.health),
        "trauma": float(lonk.trauma),
        "alive": bool(lonk.alive),
    }


def significant_changes(before, after):
    events = []
    if before["location"] != after["location"]:
        events.append("location_changed")
    if before["items"] != after["items"]:
        events.append("inventory_changed")
    if abs(before["health"] - after["health"]) >= 5:
        events.append("health_changed")
    if abs(before["trauma"] - after["trauma"]) >= 5:
        events.append("trauma_changed")
    if before["alive"] and not after["alive"]:
        events.append("died")
    return events


def capture_weights(network):
    return {name: np.asarray(getattr(network, name)).copy() for name in PARAMETERS}


def shifts(before, after):
    changed = {}
    for name in PARAMETERS:
        old, new = before[name], after[name]
        entries = []
        for index in np.ndindex(old.shape):
            a, b = float(old[index]), float(new[index])
            if a != b:
                entries.append({"index": list(index), "before": a, "after": b, "delta": b - a})
        if entries:
            changed[name] = entries
    return changed


def persona(lonk, xembra):
    state = xembra.get_creature_state()
    return {
        **{f"lonk.{key}": float(value) for key, value in lonk.personality.items()},
        **{f"xembra.identity.{key}": float(value) for key, value in state["identity"].items()
           if isinstance(value, (int, float))},
        **{f"xembra.{key}": float(state[key]) for key in ("energy", "curiosity", "relationship", "attachment")},
    }


class Telemetry:
    def __init__(self, path):
        self.path = path
        self.session = uuid4().hex
        self.exposure = None
        self.latest_event = None
        self.actions = {}

    def write(self, record_type, tick, **data):
        record = {
            "type": record_type,
            "session": self.session,
            "utc": datetime.now(timezone.utc).isoformat(),
            "tick": tick,
            **data,
        }
        try:
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
        except (OSError, ValueError) as error:
            print(f"Telemetry write failed: {error}")

    def attach(self, lonk, on_action=None):
        act = lonk.act
        record = lonk.brain.record
        last_credit = None

        def measured_record(state, action, reward, next_state):
            nonlocal last_credit
            last_credit = {"policy_action": lonk.ACTIONS[action], "reward": float(reward)}
            return record(state, action, reward, next_state)

        def measured_act(action=None):
            nonlocal last_credit
            last_credit = None
            before = environment(lonk)
            network = lonk.brain.nn
            updates = network.updates
            weights = capture_weights(network)
            result = act(action)
            after = environment(lonk)
            events = significant_changes(before, after)
            verb = action.get("verb") if isinstance(action, dict) else action
            self.actions[lonk.semantic_id] = verb
            if on_action:
                on_action(lonk, verb, before["location"])
            if events:
                after_updates = network.updates
                changes = shifts(weights, capture_weights(network))
                payload = {
                    "agent_id": lonk.semantic_id,
                    "agent_name": lonk.name,
                    "events": events,
                    "action": verb,
                    "environment_before": before,
                    "environment_after": after,
                    "optimizer_updates_before": int(updates),
                    "optimizer_updates_after": int(after_updates),
                    "training_credit": last_credit,
                    "changes": changes,
                }
                tick = lonk.world.tick
                self.latest_event = (tick, payload)
                self.write("weight_interaction", tick, **payload)
            return result

        lonk.brain.record = measured_record
        lonk.act = measured_act

    def begin(self, label, tick, values):
        label = " ".join(label.split())[:100]
        if not label:
            return "Use /stim followed by a label such as /stim friendly greetings."
        if self.exposure:
            self.stop(tick, values)
        self.exposure = {"id": uuid4().hex, "label": label, "start_tick": tick,
                         "samples": 0, "baseline": values}
        self.write("exposure_started", tick, exposure=self.exposure["id"], stimulus=label, persona=values)
        return f"Tracking stimulus: {label}. Chat and world ticks count as samples."

    def sample(self, tick, kind, values):
        if self.exposure:
            self.exposure["samples"] += 1
            self.write("exposure_sample", tick, exposure=self.exposure["id"],
                       stimulus=self.exposure["label"], sample=self.exposure["samples"],
                       activity=kind, persona=values)

    def report(self, tick, values):
        if not self.exposure:
            return "No active exposure. Start one with /stim friendly greetings."
        baseline = self.exposure["baseline"]
        summary = [f"{self.exposure['label']} | {self.exposure['samples']} samples | "
                   f"world ticks {self.exposure['start_tick']} to {tick}"]
        for key in sorted(baseline.keys() & values.keys()):
            change = values[key] - baseline[key]
            if abs(change) > 1e-6:
                summary.append(f"  {key}: {baseline[key]:.4f} -> {values[key]:.4f} ({change:+.4f})")
        if len(summary) == 1:
            summary.append("  No measured changes yet.")
        return "\n".join(summary)

    def stop(self, tick, values):
        report = self.report(tick, values)
        if self.exposure:
            self.write("exposure_ended", tick, exposure=self.exposure["id"], stimulus=self.exposure["label"],
                       samples=self.exposure["samples"], persona=values)
            self.exposure = None
        return report

    def weights_report(self):
        if self.latest_event is None:
            return f"No significant world event recorded this session. Log: {self.path}"
        tick, event = self.latest_event
        count = sum(map(len, event["changes"].values()))
        summary = [
            f"Tick {tick} | {event['agent_name']} | {', '.join(event['events'])} | "
            f"{event['optimizer_updates_after'] - event['optimizer_updates_before']} optimizer updates | {count} parameters changed"
        ]
        for name, entries in event["changes"].items():
            largest = max(entries, key=lambda item: abs(item["delta"]))
            index = ",".join(str(part) for part in largest["index"])
            summary.append(f"  {name}[{index}] {largest['before']:.8g} -> {largest['after']:.8g} "
                           f"({largest['delta']:+.8g}, {len(entries)} changed)")
        summary.append(f"Exact coordinates and event details: {self.path}")
        return "\n".join(summary)
