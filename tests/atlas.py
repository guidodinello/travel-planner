"""A small invented world as TopoJSON, for testing trip_site.py without the npm map data.

Every polygon is a box, its rings quantized and delta-encoded the way world-atlas stores them.
"""

import json
from itertools import pairwise
from pathlib import Path

SCALE = 0.001
TRANSLATE = (-180.0, -90.0)

Box = tuple[float, float, float, float]  # lon min, lat min, lon max, lat max


def box_ring(box: Box) -> list[tuple[float, float]]:
    x0, y0, x1, y1 = box
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]


# key -> polygons; a polygon is its outer ring then its holes, each ring a list of points.
WORLD: dict[str, list[list[list[tuple[float, float]]]]] = {
    # A large country with a hole, and the country inside the hole (Lesotho in South Africa).
    "900": [[box_ring((-10, 30, 10, 50)), box_ring((-2, 38, 2, 42))]],
    "901": [[box_ring((-2, 38, 2, 42))]],
    # A tiny island, 2 km across.
    "902": [[box_ring((20, 35, 20.02, 35.02))]],
    # A country cut at 180 degrees, as the data cuts Fiji: one ring each side.
    "903": [
        [box_ring((178, -20, 180, -15))],
        [box_ring((-180, -20, -178, -15))],
    ],
    # A country whose one ring crosses 180 degrees inside the ring.
    "904": [[[(179.0, -30.0), (-179.0, -30.0), (-179.0, -28.0), (179.0, -28.0), (179.0, -30.0)]]],
    # A southern country.
    "905": [[box_ring((140, -45, 160, -30))]],
    # Land round the south pole, as the data draws Antarctica.
    "906": [[[(-180.0, -70.0), (-90.0, -72.0), (0.0, -70.0), (90.0, -72.0), (180.0, -70.0)]]],
}


def encode_ring(ring: list[tuple[float, float]]) -> list[list[int]]:
    points = [
        (round((x - TRANSLATE[0]) / SCALE), round((y - TRANSLATE[1]) / SCALE)) for x, y in ring
    ]
    deltas = [list(points[0])]
    for (x0, y0), (x1, y1) in pairwise(points):
        deltas.append([x1 - x0, y1 - y0])
    return deltas


def topology(collection: str, world: dict = WORLD) -> dict:
    arcs: list[list[list[int]]] = []
    geometries = []
    for key, polygons in world.items():
        encoded = []
        for polygon in polygons:
            rings = []
            for ring in polygon:
                arcs.append(encode_ring(ring))
                rings.append([len(arcs) - 1])
            encoded.append(rings)
        geometry = {"type": "MultiPolygon", "arcs": encoded, "properties": {"name": key}}
        if collection == "countries":
            geometry["id"] = key
        geometries.append(geometry)
    return {
        "type": "Topology",
        "transform": {"scale": [SCALE, SCALE], "translate": list(TRANSLATE)},
        "objects": {collection: {"type": "GeometryCollection", "geometries": geometries}},
        "arcs": arcs,
    }


def write_atlas(folder: Path) -> Path:
    """The invented world as the two files trip_site.py reads, in `folder`."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "countries-10m.json").write_text(json.dumps(topology("countries")))
    (folder / "land-110m.json").write_text(json.dumps(topology("land")))
    return folder
