"""Loopback-only oscilloscope bridge for the local Jarvis terminal."""

from collections import deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Lock, Thread

ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/scope.js": ("scope.js", "text/javascript; charset=utf-8"),
    "/three.min.js": ("three.min.js", "text/javascript; charset=utf-8"),
    "/orbit-controls.js": ("orbit-controls.js", "text/javascript; charset=utf-8"),
    "/duet": ("duet.html", "text/html; charset=utf-8"),
    "/duet.js": ("duet.js", "text/javascript; charset=utf-8"),
}
WEB = Path(__file__).resolve().with_name("jarvis_scope_web")


class Scope:
    def __init__(self, telemetry=None):
        self.samples = deque(maxlen=1600)
        self.lock = Lock()
        self.server = None
        self.sequence = 0
        self.telemetry = telemetry
        self.energy_by_kind = {}
        self.world_map = []
        self.music = deque(maxlen=64)
        self.music_sequence = 0

    def music_event(self, **event):
        with self.lock:
            self.music_sequence += 1
            record = {"id": self.music_sequence, **event}
            self.music.append(record)
        return record

    def update_map(self, world):
        civ = world.civilization
        rooms = [
            {"name": name, "paths": list(civ.edges.get(name, ())),
             "items": [item["name"] for item in room.get("dropped", ())],
             "lonks": [lonk.name for lonk in world.lonks
                       if lonk.alive and lonk.territory == name]}
            for name, room in civ.rooms.items()
        ]
        with self.lock:
            self.world_map = rooms

    def sample(self, world, lonk, xembra, activity, *, action=None, room_before=None,
               paradigm_shift=None, fork_decision_id=None, high_conflict=False):
        if lonk is None:
            return
        state = xembra.get_creature_state()
        self.sequence += 1
        values = [float(n) for n in lonk.state]
        energy = float(state["energy"])
        if activity == "start":
            for kind in ("world_tick", "chat", "action"):
                self.energy_by_kind[lonk.semantic_id, kind] = energy
        key = (lonk.semantic_id, activity)
        previous = self.energy_by_kind.get((lonk.semantic_id, "world_tick") if fork_decision_id else key)
        self.energy_by_kind[key] = energy
        brain = world.reservoir_for(lonk)
        reservoir = brain.signal()
        sample = {
            "id": self.sequence, "kind": activity, "tick": world.tick,
            "agent_id": lonk.semantic_id, "agent_name": lonk.name,
            "energy_source": "shared XEMBRA session",
            "session_id": self.telemetry.session if self.telemetry else None,
            "tick_index": world.tick, "timestamp": datetime.now(timezone.utc).isoformat(),
            "room_id": lonk.territory, "room_before": room_before,
            "inventory": sorted(str(item.get("name", "item")) for item in lonk.items),
            "action_taken": action, "alive": bool(lonk.alive),
            "psi": values[0], "theta": values[1], "arousal": values[2],
            "valence": values[3], "energy": energy,
            "delta_energy": energy - previous if previous is not None else None,
            "persona_drift": float(state["identity"]["drift"]),
            "identity_drift": float(state["identity"]["drift"]),
            "coherence": float(state["identity"]["self_coherence"]),
            "memory_count": int(state["memory_count"]),
            "state": values, "reservoir": reservoir, "wiring": brain.mode,
            "style": state["response"]["style"],
            "geometry": {
                "theta_deg": min(1.0, max(0.0, values[1])) * 720,
                "beta": min(0.9, abs(reservoir)),
                "gamma": None, "pump": None,
                "energy_scale": energy / 100,
            },
        }
        if paradigm_shift is not None:
            sample["paradigm_shift"] = paradigm_shift
        if fork_decision_id is not None:
            sample["fork_decision_id"] = fork_decision_id
            sample["high_conflict"] = high_conflict
        if self.telemetry:
            disk = {key: value for key, value in sample.items() if key != "tick"}
            self.telemetry.write("scope_sample", world.tick, **disk)
        with self.lock:
            self.samples.append(sample)

    def start(self):
        scope = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path in ("/live", "/map", "/music"):
                    with scope.lock:
                        if self.path == "/live":
                            data = list(scope.samples)
                        elif self.path == "/map":
                            data = scope.world_map
                        else:
                            data = list(scope.music)
                        content = json.dumps(data).encode("utf-8")
                    mime = "application/json"
                elif self.path in ASSETS:
                    filename, mime = ASSETS[self.path]
                    content = (WEB / filename).read_bytes()
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)

            def log_message(self, *args):
                pass

        if self.server is None:
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            Thread(target=server.serve_forever, daemon=True).start()
            self.server = server
        return f"http://127.0.0.1:{self.server.server_port}/"

    def close(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
