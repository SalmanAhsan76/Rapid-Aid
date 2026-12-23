"""Shortest road distances on the cached Islamabad–Rawalpindi simulation network."""

import gzip
import json
from collections import defaultdict
from functools import lru_cache
from math import asin, cos, radians, sin, sqrt
from pathlib import Path
from threading import Lock
from zipfile import ZipFile
from array import array

from .astar import search_validated_graph, validate_edges


def metres(first, second):
    lat1, lon1 = map(radians, first)
    lat2, lon2 = map(radians, second)
    hav = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 12_742_000 * asin(min(1, sqrt(hav)))


DATA = Path(__file__).resolve().parents[1] / "data"
PACK = DATA / "routing-v1.zip"
_load_lock = Lock()


class Points:
    def __init__(self, coordinates):
        self.coordinates = coordinates

    def __getitem__(self, i):
        return [self.coordinates[2*i], self.coordinates[2*i+1]]


class Roads:
    def __init__(self, offsets, targets, weights):
        self.offsets, self.targets, self.weights = offsets, targets, weights

    def __getitem__(self, i):
        return [(self.targets[j], self.weights[j])
                for j in range(self.offsets[i], self.offsets[i+1])]


def build_pack(destination):
    # Build once in the Docker image, keeping JSON expansion out of requests.
    with gzip.open(DATA / "twin-city-roads.json.gz", "rt") as source:
        data = json.load(source)
    points = data["nodes"]
    graph = {i: [] for i in range(len(points))}
    for start, end in data["edges"]:
        graph[start].append((end, metres(points[start], points[end])))
    validate_edges(graph)
    offsets = array("I", [0])
    targets, weights = array("I"), array("d")
    for edges in graph.values():
        for end, weight in edges:
            targets.append(end)
            weights.append(weight)
        offsets.append(len(targets))
    with ZipFile(destination, "w") as archive:
        archive.writestr("points", array("d", (v for p in points for v in p)).tobytes())
        archive.writestr("offsets", offsets.tobytes())
        archive.writestr("targets", targets.tobytes())
        archive.writestr("weights", weights.tobytes())


def load_pack(source):
    with ZipFile(source) as archive:
        points = Points(memoryview(archive.read("points")).cast("d"))
        graph = Roads(memoryview(archive.read("offsets")).cast("I"),
                      memoryview(archive.read("targets")).cast("I"),
                      memoryview(archive.read("weights")).cast("d"))
    grid = defaultdict(list)
    for i, (lat, lon) in enumerate(points):
        grid[int(lat * 200), int(lon * 200)].append(i)
    return points, graph, grid


@lru_cache(maxsize=1)
def _network():
    if PACK.exists():
        return load_pack(PACK)
    from tempfile import TemporaryFile
    with TemporaryFile() as file:
        build_pack(file)
        return load_pack(file)


def network():
    with _load_lock:
        return _network()


if __name__ == "__main__":
    build_pack(PACK)


@lru_cache(maxsize=2048)
def nearest_node(latitude, longitude):
    points, _, grid = network()
    target = (latitude, longitude)
    row, col = int(latitude * 200), int(longitude * 200)
    candidates = (i for y in range(row - 1, row + 2) for x in range(col - 1, col + 2)
                  for i in grid.get((y, x), ()))
    distance, node = min(((metres(points[i], target), i) for i in candidates), default=(float("inf"), None))
    return node if distance <= 350 else None


def road_route(start, goal):
    points, graph, _ = network()
    result = search_validated_graph(graph, start, goal, lambda a, b: metres(points[a], points[b]))
    if result.cost is None:
        return None
    return result.cost, [points[node] for node in result.path]
