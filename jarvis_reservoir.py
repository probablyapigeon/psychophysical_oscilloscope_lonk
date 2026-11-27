"""Fixed graph reservoir for Jarvis's existing action network."""

from functools import lru_cache
from math import cos, pi, sin, sqrt

import numpy as np

MODES = ("penrose", "grid", "classic")
EVENTS = {
    "chat": ((0.0, 0.0), 0.65),
    "travel": ((-0.22, 0.06), -0.70),
    "shiny": ((0.24, 0.06), 0.85),
}
PHI = (1 + sqrt(5)) / 2


def blend(a, b):
    return tuple(x + (y - x) / PHI for x, y in zip(a, b))


def penrose():
    def turn(i):
        return cos(i * pi / 5), sin(i * pi / 5)

    triangles = []
    for i in range(10):
        a, b = turn(i - 0.5), turn(i + 0.5)
        triangles.append((0, (0, 0), a, b) if i % 2 else (0, (0, 0), b, a))
    for _ in range(4):
        pieces = []
        for kind, a, b, c in triangles:
            if kind == 0:
                p = blend(a, b)
                pieces.extend(((0, c, p, b), (1, p, c, a)))
            else:
                q, r = blend(b, a), blend(b, c)
                pieces.extend(((1, r, c, a), (1, q, r, b), (0, r, q, a)))
        triangles = pieces

    vertices, edges = {}, set()
    for _, a, b, c in triangles:
        patch = []
        for point in (a, b, c):
            key = tuple(round(value, 9) for value in point)
            patch.append(vertices.setdefault(key, len(vertices)))
        edges.update(tuple(sorted(pair)) for pair in zip(patch, patch[1:] + patch[:1]))
    return list(vertices), sorted(edges)


def triangular(count):
    radius = int(sqrt(count)) + 1
    sites = sorted(
        ((q, r) for q in range(-radius, radius + 1) for r in range(-radius, radius + 1)),
        key=lambda site: (site[0] ** 2 + site[0] * site[1] + site[1] ** 2, site),
    )[:count]
    scale = max(sqrt(q * q + q * r + r * r) for q, r in sites)
    points = [((q + r / 2) / scale, sqrt(3) * r / (2 * scale)) for q, r in sites]
    ids = {site: i for i, site in enumerate(sites)}
    edges = []
    for i, (q, r) in enumerate(sites):
        for dq, dr in ((1, 0), (0, 1), (-1, 1)):
            if (q + dq, r + dr) in ids:
                edges.append((i, ids[q + dq, r + dr]))
    return points, edges


@lru_cache(maxsize=2)
def topology(mode):
    points, edges = penrose()
    if mode == "grid":
        points, edges = triangular(len(points))
    neighbors = [[] for _ in points]
    for i, j in edges:
        neighbors[i].append(j)
        neighbors[j].append(i)
    width = max(map(len, neighbors))
    indices = np.zeros((len(points), width), dtype=int)
    weights = np.zeros_like(indices, dtype=float)
    for i, adjacent in enumerate(neighbors):
        indices[i, :len(adjacent)] = adjacent
        weights[i, :len(adjacent)] = 1 / len(adjacent)
    coords = np.asarray(points)
    anchors = {event: int(np.argmin(np.sum((coords - point) ** 2, axis=1)))
               for event, (point, _) in EVENTS.items()}
    return indices, weights, anchors


class Reservoir:
    def __init__(self, mode="penrose", saved=None):
        if mode not in MODES:
            raise ValueError(f"Unknown brain mode: {mode}")
        self.mode = mode
        self.pending = set()
        self.state = np.zeros(0)
        if mode == "classic":
            return
        self.indices, self.weights, self.anchors = topology(mode)
        self.state = np.zeros(len(self.indices))
        if saved and saved.get("version") == 1:
            values = np.asarray(saved.get("state", []), dtype=float)
            if values.shape == self.state.shape and np.isfinite(values).all():
                self.state = np.clip(values, -1, 1)
                self.pending = set(saved.get("pending", [])) & EVENTS.keys()

    def pulse(self, event):
        if self.mode != "classic" and event in EVENTS:
            self.pending.add(event)

    def step(self):
        if self.mode == "classic":
            return
        update = 0.48 * self.state + 0.45 * np.sum(self.state[self.indices] * self.weights, axis=1)
        for event in sorted(self.pending):
            update[self.anchors[event]] += EVENTS[event][1]
        self.state = np.tanh(update)
        self.pending.clear()

    def signal(self):
        if self.mode == "classic":
            return 0.0
        taps = [self.state[self.anchors[event]] for event in EVENTS]
        return float(np.clip(1.8 * np.mean(taps), -1, 1))

    def snapshot(self):
        return {"version": 1, "mode": self.mode, "state": self.state.tolist(), "pending": sorted(self.pending)}
