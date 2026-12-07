"""Owner A: build the help-point snapshot from an OpenStreetMap extract.

Reads the same region file the own routing server uses (`infra/osrm/prepare.sh`
downloads it) and writes `app/modules/journeys/data/help_points_<country>.json`.
Only police stations for now (`amenity=police`): unlike shops or clinics, a
police station is a place to ask for help whatever the time, and OpenStreetMap
has no reliable opening hours or crowd data to say the same of anything else.

pyosmium is needed only to run this script, not by the API:

    python -m venv /tmp/osm && /tmp/osm/bin/pip install osmium
    /tmp/osm/bin/python scripts/extract_help_points.py [region.osm.pbf] [--country lk]

A station is often mapped twice, as a point and as a building outline. Two
records of the same kind within MERGE_M of each other, with the same name or
one of them unnamed, are kept once.
"""

import argparse
import json
import math
from datetime import date
from pathlib import Path

import osmium

KINDS = {("amenity", "police"): "police"}
MERGE_M = 80.0
ROOT = Path(__file__).resolve().parents[1]


def _distance_m(a: dict, b: dict) -> float:
    lat = math.radians((a["lat"] + b["lat"]) / 2)
    dx = math.radians(b["lon"] - a["lon"]) * math.cos(lat)
    dy = math.radians(b["lat"] - a["lat"])
    return 6_371_008.8 * math.hypot(dx, dy)


class HelpPoints(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.points: list[dict] = []

    @staticmethod
    def _kind(tags):
        for (key, value), kind in KINDS.items():
            if tags.get(key) == value:
                return kind
        return None

    def _add(self, kind, tags, lat, lon, osm_id):
        self.points.append({
            "id": osm_id, "kind": kind,
            "name": tags.get("name") or None,
            "name_si": tags.get("name:si") or None,
            "name_ta": tags.get("name:ta") or None,
            "lat": round(lat, 6), "lon": round(lon, 6),
        })

    def node(self, node):
        kind = self._kind(node.tags)
        if kind and node.location.valid():
            self._add(kind, node.tags, node.location.lat, node.location.lon, f"n{node.id}")

    def way(self, way):
        kind = self._kind(way.tags)
        if kind is None:
            return
        found = [(n.location.lat, n.location.lon) for n in way.nodes if n.location.valid()]
        if found:
            self._add(kind, way.tags, sum(p[0] for p in found) / len(found),
                      sum(p[1] for p in found) / len(found), f"w{way.id}")


def merge(points: list[dict]) -> list[dict]:
    """Keep one record per station; a named record wins over an unnamed one."""
    kept: list[dict] = []
    for point in sorted(points, key=lambda p: (p["name"] is None, p["id"])):
        same = next((k for k in kept if k["kind"] == point["kind"]
                     and (point["name"] is None or k["name"] is None or k["name"] == point["name"])
                     and _distance_m(k, point) <= MERGE_M), None)
        if same is None:
            kept.append(point)
        else:
            for key in ("name", "name_si", "name_ta"):
                same[key] = same[key] or point[key]
    return kept


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", nargs="?", default=str(ROOT / "infra/osrm/data/region.osm.pbf"))
    parser.add_argument("--country", default="lk")
    args = parser.parse_args()
    source = Path(args.source)
    if not source.exists():
        raise SystemExit(f"No map extract at {source}; run infra/osrm/prepare.sh first.")

    handler = HelpPoints()
    handler.apply_file(str(source), locations=True, idx="flex_mem")
    points = sorted(merge(handler.points), key=lambda p: (p["kind"], p["lat"], p["lon"]))
    out = ROOT / f"app/modules/journeys/data/help_points_{args.country}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({
        "attribution": "© OpenStreetMap contributors, ODbL",
        "source": source.name, "extracted_on": date.today().isoformat(),
        "kinds": sorted(set(KINDS.values())), "points": points,
    }, ensure_ascii=False, indent=0) + "\n")
    print(f"{len(handler.points)} records, {len(points)} after merging -> {out.relative_to(ROOT)} "
          f"({out.stat().st_size / 1024:.0f} KB); {sum(1 for p in points if p['name'])} named")


if __name__ == "__main__":
    main()
