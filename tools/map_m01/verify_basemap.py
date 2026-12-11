"""Reproduce projection QA and test the polygon/mask contract on synthetic fixtures."""
import argparse
import importlib
import json
import sys
from pathlib import Path

from pyproj import Geod
import shapely as s
from shapely.geometry import Point, Polygon, box, shape
from shapely.ops import transform

from build_basemap import REGIONS, collect, distance, projectors


def validate(project, candidate, reference=None):
    geod = Geod(ellps="WGS84")
    sys.path.insert(0, str(project / "ui"))
    old_map = importlib.import_module("地图")
    forward, inverse = projectors()
    data = json.loads(candidate.read_text(encoding="utf-8"))
    bounds = data["bounds"]
    west, south, east, north = bounds
    errors = {"existing_wgs84_m": 0, "candidate_wgs84_m": 0}
    scale_x, scale_y = [], []
    for i in range(65):
        for j in range(38):
            lon, lat = west + (east-west)*i/64, south + (north-south)*j/37
            for key, to_map, to_geo in (
                ("existing_wgs84_m", old_map.投影, old_map.逆投影),
                ("candidate_wgs84_m", forward, inverse),
            ):
                lon2, lat2 = to_geo(*to_map(lon, lat))
                errors[key] = max(errors[key], geod.inv(lon, lat, lon2, lat2)[2])
            x, y = forward(lon, lat)
            for azimuth, sample in ((90, scale_x), (0, scale_y)):
                lon2, lat2, _ = geod.fwd(lon, lat, azimuth, 1000)
                x2, y2 = forward(lon2, lat2)
                sample.append(((x2-x)**2 + (y2-y)**2)**.5 / 1000)
    assert max(errors.values()) < 1
    frame = box(-1, -1, 10, 10)
    mainland = Polygon([(0,0),(5,0),(5,5),(0,5)],
                      holes=[[(1,1),(2,1),(2,2),(1,2)]])
    island = box(6,1,7,2)
    invalid = Polygon([(8,0),(9,1),(8,1),(9,0)])
    land, count = collect([mainland, island, invalid], frame, "Polygon")
    assert count == 1 and land.is_valid and land.equals(land.union(island))
    assert not land.intersects(box(1.2,1.2,1.8,1.8))
    assert any(len(piece.interiors) == 1 for piece in land.geoms)
    assert land.equals(collect([invalid, island, mainland], frame, "Polygon")[0])
    if data["coast_derived_from_land"]:
        counts = {}
        for detail, layers in data["levels"].items():
            land, coast = shape(layers["land"]), shape(layers["coast"])
            polygons = list(land.geoms) if land.geom_type == "MultiPolygon" else [land]
            assert land.is_valid
            assert all(geom.is_valid for geom in map(shape, layers.values()))
            assert abs(sum(p.area for p in polygons) - s.union_all(polygons).area) < 1e-8
            assert s.normalize(coast).equals_exact(s.normalize(land.boundary.difference(box(*bounds).boundary)), 0)
            for lon, lat in ((109.72, 19.10), (120.90, 23.70)):
                point = Point(lon, lat)
                if box(*bounds).contains(point):
                    assert land.covers(point), (detail, lon, lat)
            counts[detail] = len(polygons)
        if len(set(counts.values())) != 1:
            print(f"Clipped component counts vary by level: {counts}", file=sys.stderr)
    result = {"roundtrip": errors, "grid_points": 65*38,
              "map_m_per_wgs84_m_min": min(scale_x+scale_y),
              "map_m_per_wgs84_m_max": max(scale_x+scale_y),
              "synthetic_and_candidate_tests": "passed"}
    if data["coast_derived_from_land"]:
        result["component_counts"] = counts
    if reference:
        ref = json.loads(reference.read_text(encoding="utf-8"))
        if data["bounds"] != ref["bounds"]:
            raise ValueError("Candidate and reference windows must match")
        candidate_coast = shape(data["levels"]["fine"]["coast"])
        ref_coast = shape(ref["levels"]["fine"]["coast"])
        am, bm = [transform(forward, g) for g in (candidate_coast, ref_coast)]
        result["independent_dataset_consistency"] = {}
        for name, bounds in REGIONS.items():
            if name in ("Yangtze-mid", "Yellow-River", "Poyang-Dongting"):
                continue
            window = box(*bounds)
            a = transform(forward, candidate_coast.intersection(window))
            b = transform(forward, ref_coast.intersection(window))
            result["independent_dataset_consistency"][name] = {
                "candidate_to_reference": distance(a, bm, inverse, 1000),
                "reference_to_candidate": distance(b, am, inverse, 1000),
            }
    print(json.dumps(result, indent=2))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--reference", type=Path)
    args = parser.parse_args()
    validate(args.project, args.candidate, args.reference)


