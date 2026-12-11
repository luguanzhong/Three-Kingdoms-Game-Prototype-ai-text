"""Build and inspect an offline M0.1 basemap, without editing the game."""
import argparse
import hashlib
from io import BytesIO
import json
import math
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import shapefile
import shapely as s
from shapely.geometry import LineString, Polygon, box, mapping, shape
from shapely.ops import transform

GSHHG_SHA = "8dbbe7e071e77e9e75f2d639239099ebca8d5c16d6a07df8169729d49f15cf41"
R = 6371008.8
WINDOW = (73, 18, 136, 55)
REGIONS = {
    "Liaodong": (119.5, 38.2, 124.6, 40.8),
    "Shandong": (119, 35.7, 123, 38.2),
    "Bohai": (117.3, 37.1, 121.5, 40.9),
    "Yangtze-estuary": (120.6, 30.7, 123, 32.5),
    "Hangzhou-bay": (120.1, 29.7, 122.7, 30.95),
    "Pearl-estuary": (112.7, 21.5, 114.8, 23),
    "Leizhou": (109.5, 19.9, 111.1, 21.5),
    "Hainan": (108.4, 17.8, 111.5, 20.2),
    "Taiwan": (119.5, 21.7, 122.3, 25.5),
    "Korea": (124, 33, 130, 42),
    "Yangtze-mid": (110.7, 28, 117.5, 32),
    "Yellow-River": (107, 34, 115, 40),
    "Poyang-Dongting": (111, 27.5, 117.6, 30.5),
}


def projectors(central=105):
    p1, p2 = map(math.radians, (25, 47))
    n = math.log(math.cos(p1) / math.cos(p2)) / math.log(
        math.tan(math.pi / 4 + p2 / 2) / math.tan(math.pi / 4 + p1 / 2))
    f = R * math.cos(p1) * math.tan(math.pi / 4 + p1 / 2) ** n / n
    origin = f / math.tan(math.pi / 4 + math.radians(36) / 2) ** n

    def forward(lon, lat):
        r = f / math.tan(math.pi / 4 + math.radians(lat) / 2) ** n
        a = math.radians(lon - central) * n
        return r * math.sin(a), origin - r * math.cos(a)

    def inverse(x, y):
        r = math.hypot(x, origin - y)
        a = math.atan2(x, origin - y)
        return central + math.degrees(a / n), math.degrees(
            2 * math.atan((f / r) ** (1 / n)) - math.pi / 2)

    return forward, inverse


def parts(g, kind):
    if g.is_empty:
        return
    if g.geom_type == kind:
        yield g
    elif hasattr(g, "geoms"):
        for child in g.geoms:
            yield from parts(child, kind)


def archive(path, member, region):
    # The fixed upstream archives use geographic WGS84 longitude/latitude.
    # Confirm embedded CRS whenever provided and reject incompatible metadata.
    with ZipFile(path) as z:
        shp = next(n for n in z.namelist() if n.endswith("/" + member) or n == member)
        prj = shp[:-4] + ".prj"
        if prj in z.namelist():
            wkt = z.read(prj).decode("utf-8-sig").upper()
            if not wkt.startswith(("GEOGCS", "GEOGCRS")) or not any(
                name in wkt for name in ("WGS_1984", "WGS 84", "WORLD GEODETIC SYSTEM 1984")):
                raise ValueError(f"{path} contains unsupported CRS: {wkt[:80]}")
        # Shapefile readers seek frequently. Avoid repeatedly inflating a ZIP
        # member when the reader seeks backwards.
        with BytesIO(z.read(shp)) as stream:
            reader = shapefile.Reader(shp=stream)
            for item in reader.iterShapes(bbox=region.bounds):
                yield shape(item.__geo_interface__)

def gshhg_wheel_land(path, region):
    """Read L1 polygons from the Basemap 2.0.0 GSHHG 2.3.6 full-detail archive."""
    with ZipFile(path) as z:
        meta = next(n for n in z.namelist() if n.endswith("/gshhsmeta_f.dat"))
        binary = next(n for n in z.namelist() if n.endswith("/gshhs_f.dat"))
        south, north = region.bounds[1::2]
        with BytesIO(z.read(binary)) as stream:
            for row in z.read(meta).decode("ascii").splitlines():
                level, _, count, lower, upper, offset, length, *_ = row.split()
                if level != "1" or float(upper) < south or float(lower) > north:
                    continue
                stream.seek(int(offset))
                xy = np.frombuffer(stream.read(int(length)), dtype="<f4").reshape((-1, 2))
                if len(xy) != int(count):
                    raise ValueError("GSHHG Basemap archive has inconsistent geometry byte counts")
                polygon = Polygon(xy)
                if box(*polygon.bounds).intersects(region):
                    yield polygon

def geographic_features(path, source_crs):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if data["type"] != "FeatureCollection":
        raise ValueError("Expected a GeoJSON FeatureCollection")
    if source_crs in ("EPSG:4326", "OGC:CRS84"):
        convert = lambda g: g
    else:
        from pyproj.transformer import TransformerGroup
        group = TransformerGroup(source_crs, "OGC:CRS84", always_xy=True, allow_ballpark=False)
        if not group.best_available or not group.transformers:
            raise ValueError("No verified datum transformation available; supply operation and metadata")
        operation = group.transformers[0]
        print(f"CRS operation: {operation.description}; stated accuracy {operation.accuracy} m")
        convert = lambda g: transform(operation.transform, g)
    for feature in data["features"]:
        if feature["geometry"]:
            yield convert(shape(feature["geometry"]))


def collect(items, region, kind):
    pieces = []
    invalid = 0
    for g in items:
        if not g.is_valid:
            invalid += 1
            g = s.make_valid(g)
        pieces.extend(parts(g.intersection(region), kind))
    if not pieces:
        return (Polygon() if kind == "Polygon" else LineString()), invalid
    return s.normalize(s.union_all(pieces)), invalid


def line_sample(g, spacing):
    for line in parts(g, "LineString"):
        xy = np.asarray(line.coords)
        chainage = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
        count = max(1, math.ceil(chainage[-1] / spacing))
        at = np.linspace(0, chainage[-1], count+1)
        yield from s.points(np.interp(at, chainage, xy[:,0]), np.interp(at, chainage, xy[:,1]))

def metrics(values):
    if not values:
        return None
    data = sorted(values)
    return {
        "n": len(data), "mean_m": round(sum(data) / len(data), 3),
        "median_m": round((data[len(data)//2] + data[(len(data)-1)//2]) / 2, 3),
        "p95_m": round(data[math.ceil(.95 * len(data)) - 1], 3),
        "max_m": round(data[-1], 3),
    }


def distance(source, target, inverse, spacing):
    if source.is_empty or target.is_empty:
        return None
    coordinates = list(line_sample(source, spacing))
    if not coordinates:
        return None
    segments = []
    for line in parts(target, "LineString"):
        xy = list(line.coords)
        segments.extend(LineString(xy[i:i+65]) for i in range(0, len(xy)-1, 64))
    tree = s.STRtree(segments)
    indexes, sample_distances = tree.query_nearest(coordinates, all_matches=False, return_distance=True)
    distances = [0.0] * len(coordinates)
    for i, d in zip(indexes[0], sample_distances):
        distances[i] = float(d)
    result = metrics(distances)
    point = coordinates[distances.index(max(distances))]
    result["max_lonlat"] = inverse(point.x, point.y)
    return result


def dem_hook():
    return {
        "status": "reserved", "format": "external GeoTIFF with declared CRS and vertical datum",
        "required": ["sha256", "vertical_datum", "nodata", "pixel_size", "bounds"],
    }


def fingerprint(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True,
                               separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8")


def build(args):
    region = box(*args.bounds)
    forward, inverse = projectors()
    source_region = region.buffer(.15, join_style="mitre")
    old = json.loads(args.baseline.read_text(encoding="utf-8-sig"))
    base = old["底图"]
    outlines = [base["中国轮廓"], *base["岛屿"].values()]
    old_land, bad_old = collect((Polygon(ring) for ring in outlines), region, "Polygon")
    old_coast, _ = collect((LineString(line) for line in base["海岸线"]), region, "LineString")
    old_rivers, _ = collect((LineString(x["点"]) for x in old["水系"] if x["类型"] == "河流"),
                            region, "LineString")
    old_lakes, _ = collect((Polygon(x["点"]) for x in old["水系"] if x["类型"] == "湖泊"),
                           region, "Polygon")
    inputs = {"baseline": fingerprint(args.baseline)}
    if args.land_crs:
        inputs_crs = args.land_crs
    else:
        inputs_crs = "OGC:CRS84 (longitude, latitude)"
    if args.gshhg:
        inputs["gshhg_shp_2.3.7"] = fingerprint(args.gshhg)
        if inputs["gshhg_shp_2.3.7"] != GSHHG_SHA:
            raise ValueError("GSHHG archive SHA-256 differs from upstream release")
        land, invalid = collect(archive(args.gshhg, "GSHHS_f_L1.shp", source_region), source_region, "Polygon")
        candidate_mode = "gshhg-full"
    elif args.gshhg_l1:
        inputs["gshhg_l1_repacked"] = fingerprint(args.gshhg_l1)
        with ZipFile(args.gshhg_l1) as recovered:
            item = recovered.getinfo("GSHHS_f_L1.shp")
            if item.file_size != 161320396 or item.CRC != 0x4e749c73 or recovered.testzip() is not None:
                raise ValueError("Unexpected or incomplete GSHHG L1 member")
            with recovered.open(item) as stream:
                inputs["gshhg_l1_shp"] = hashlib.file_digest(stream, "sha256").hexdigest()
                if inputs["gshhg_l1_shp"] != "121435427911ea80624802e0f352d777eaf6ba6966ca5f07e687650e95329fd9":
                    raise ValueError("GSHHG L1 bytes differ from the recorded archive member")
        land, invalid = collect(archive(args.gshhg_l1, "GSHHS_f_L1.shp", source_region),
                                source_region, "Polygon")
        candidate_mode = "GSHHG-2.3.7-full-L1"
    elif args.gshhg_wheel:
        inputs["gshhg_2.3.6_basemap_data_hires_2.0.0"] = fingerprint(args.gshhg_wheel)
        land, invalid = collect(gshhg_wheel_land(args.gshhg_wheel, source_region),
                                source_region, "Polygon")
        candidate_mode = "GSHHG-2.3.6-full-Basemap"
    elif args.ne_land:
        inputs["natural_earth_land"] = fingerprint(args.ne_land)
        land, invalid = collect(archive(args.ne_land, "ne_10m_land.shp", source_region),
                                source_region, "Polygon")
        candidate_mode = "natural-earth-10m-control"
    elif args.land_geojson:
        inputs["custom_land"] = fingerprint(args.land_geojson)
        land, invalid = collect(geographic_features(args.land_geojson, args.land_crs), source_region, "Polygon")
        candidate_mode = "custom-physical-land"
    else:
        land, invalid = old_land, bad_old
        candidate_mode = "legacy-pipeline-smoke"
    source_land = land
    land = s.normalize(land.intersection(region))
    physical = bool(args.gshhg or args.gshhg_l1 or args.gshhg_wheel or args.land_geojson or args.ne_land)
    if land.is_empty:
        raise ValueError("No land in selected window")
    rivers, lakes = old_rivers, old_lakes
    if args.rivers:
        inputs["natural_earth_rivers"] = fingerprint(args.rivers)
        rivers, _ = collect(archive(args.rivers, "ne_10m_rivers_lake_centerlines.shp", region),
                            region, "LineString")
    if args.lakes:
        inputs["natural_earth_lakes"] = fingerprint(args.lakes)
        lakes, _ = collect(archive(args.lakes, "ne_10m_lakes.shp", region), region, "Polygon")
    if physical:
        # Inland water is its own layer. Keep marine land/coast semantics stable.
        coast = land.boundary.difference(region.boundary)
    else:
        # Borders of the legacy China-only mask include political segments.
        coast = old_coast
    print(f"Loaded {candidate_mode} and clipped source layers", flush=True)
    fine = {"land": land, "coast": coast, "rivers": rivers, "lakes": lakes}
    fine_m = {name: transform(forward, g) for name, g in fine.items()}

    levels = {"fine": {k: mapping(v) for k, v in fine.items()}}
    report = {"mode": candidate_mode, "bounds": args.bounds, "inputs_sha256": inputs,
              "invalid_land_inputs": invalid, "source_land_crs": inputs_crs, "topology": {}, "simplification": {},
              "comparison": {}, "projection": {}, "absolute_accuracy": "unverified"}
    physical_land_m = transform(forward, source_land) if physical else None
    for label, tolerance in (("medium", 180), ("overview", 1600)):
        print(f"Building {label} level", flush=True)
        detail_m = {k: g.simplify(tolerance, preserve_topology=True)
                    for k, g in fine_m.items() if not physical or k not in ("land", "coast")}
        detail = {k: s.normalize(transform(inverse, g)) for k, g in detail_m.items()}
        if physical:
            reduced = transform(inverse, physical_land_m.simplify(tolerance, preserve_topology=True))
            detail["land"] = s.normalize(reduced.intersection(region))
            detail["coast"] = s.normalize(detail["land"].boundary.difference(region.boundary))
            for k in ("land", "coast"):
                detail_m[k] = transform(forward, detail[k])
        # Geographic inverse can collapse near-coincident line vertices.
        fixed_rivers = s.make_valid(s.remove_repeated_points(detail["rivers"]))
        detail["rivers"] = s.normalize(s.union_all(list(parts(fixed_rivers, "LineString"))))
        detail_m["rivers"] = transform(forward, detail["rivers"])
        levels[label] = {k: mapping(v) for k, v in detail.items()}
        stats = {}
        for k in fine_m:
            a, b = fine_m[k], detail_m[k]
            if k in ("land", "lakes"):
                a, b = a.boundary, b.boundary
            if a.is_empty or b.is_empty:
                continue
            spacing = 100 if label == "medium" else 800
            ab, ba = distance(a, b, inverse, spacing), distance(b, a, inverse, spacing)
            maximum = max(ab["max_m"], ba["max_m"])
            stats[k] = {"sample_spacing_m": spacing, "sampled_max_m": maximum,
                        "continuous_upper_bound_m": round(maximum + spacing/2 + .001, 3)}
        report["simplification"][label] = stats
    print("Validating topology", flush=True)
    for level, data in levels.items():
        for layer, geometry in data.items():
            if not shape(geometry).is_valid:
                raise ValueError(f"Invalid {layer} geometry at {level}")
        geom = shape(data["land"])
        polygons = list(parts(geom, "Polygon"))
        # A GEOS-valid MultiPolygon cannot have intersecting interiors.
        overlap = 0.0 if geom.is_valid else max(0.0, sum(g.area for g in polygons) - s.union_all(polygons).area)
        coast_matches = physical and s.normalize(shape(data["coast"])).equals_exact(
            s.normalize(geom.boundary.difference(region.boundary)), 0)
        report["topology"][level] = {
            "valid": geom.is_valid, "components": len(polygons),
            "holes": sum(len(g.interiors) for g in polygons),
            "overlap_deg2": overlap,
            "coast_derived_exactly_from_land": coast_matches,
        }
        if not geom.is_valid or overlap > 1e-8 or (physical and not coast_matches):
            raise ValueError(f"Invalid land topology at {level}")
    eligible = (("coast", old_coast, coast), ("rivers", old_rivers, rivers),
                ("lake_edges", old_lakes.boundary, lakes.boundary))
    worst = 0.0
    xmin, ymin, xmax, ymax = args.bounds
    for i in range(65):
        for j in range(38):
            lon, lat = xmin + (xmax-xmin)*i/64, ymin + (ymax-ymin)*j/37
            check_lon, check_lat = inverse(*forward(lon, lat))
            worst = max(worst, R * math.radians(math.hypot(
                (check_lon-lon)*math.cos(math.radians(lat)), check_lat-lat)))
    report["projection"] = {"method": "spherical LCC, R=6371008.8m, 25/47N, 105E, origin 36N",
                            "n": 65*38, "max_roundtrip_m": worst}
    print("Measuring baseline differences", flush=True)
    compared = {key: (transform(forward, a), transform(forward, b)) for key, a, b in eligible}
    for name, bounds in REGIONS.items():
        if name in ("Yangtze-mid", "Yellow-River"):
            use = {"rivers"}
        elif name == "Poyang-Dongting":
            use = {"lake_edges"}
        else:
            use = {"coast"}
        window = box(*bounds)
        region_report = {}
        for feature, a, b in eligible:
            if feature not in use:
                continue
            if feature == "coast" and not physical or feature == "rivers" and not args.rivers or feature == "lake_edges" and not args.lakes:
                region_report[feature] = {"status": "no independent candidate for this layer"}
                continue
            # Clip source samples only. Targets extend past the region so the
            # sampling box cannot manufacture a distance at its margins.
            am, bm = compared[feature]
            region_report[feature] = {
                "old_to_candidate": distance(transform(forward, a.intersection(window)), bm, inverse, 1000),
                "candidate_to_old": distance(transform(forward, b.intersection(window)), am, inverse, 1000),
            }
        report["comparison"][name] = region_report
    args.out.mkdir(parents=True, exist_ok=True)
    write_json(args.out / "candidate.json", {
        "schema": "sanguo.physical-basemap/0.1", "crs": "OGC:CRS84",
        "bounds": args.bounds, "mode": candidate_mode, "inputs_sha256": inputs,
        "coast_derived_from_land": physical, "levels": levels, "dem": dem_hook(),
    })
    write_json(args.out / "metrics.json", report)
    if args.preview:
        preview(args.out, {"land": old_land, "coast": old_coast, "rivers": old_rivers,
                           "lakes": old_lakes}, {k: shape(v) for k, v in levels["medium"].items()},
                args.bounds, report, forward, candidate_mode)


def preview(out, old, new, bounds, report, forward, mode):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.path import Path as PlotPath
    from matplotlib.patches import PathPatch
    from matplotlib.collections import LineCollection, PatchCollection

    def draw(ax, layers, w, only=None):
        ax.set_facecolor("#dfebf2")
        clip = box(*w)
        colors = {"land": "#d8d5b9", "lakes": "#7cb3cf", "coast": "#263f4d", "rivers": "#437e9d"}
        for key in ("land", "lakes", "coast", "rivers"):
            if only and key != only:
                continue
            layer = transform(forward, layers[key].intersection(clip))
            patches = []
            for p in parts(layer, "Polygon"):
                p = s.orient_polygons(p)
                vertices, codes = [], []
                for ring in (p.exterior, *p.interiors):
                    xy = list(ring.coords)
                    vertices.extend(xy)
                    codes.extend([PlotPath.MOVETO] + [PlotPath.LINETO]*(len(xy)-2) + [PlotPath.CLOSEPOLY])
                patches.append(PathPatch(PlotPath(vertices, codes)))
            if patches:
                ax.add_collection(PatchCollection(patches, facecolor=colors[key],
                                                  edgecolor="#87949a", linewidth=.25))
            lines = [line.coords for line in parts(layer, "LineString")]
            if lines:
                ax.add_collection(LineCollection(lines, colors=colors[key], linewidths=.55))
        xmin, ymin, xmax, ymax = transform(forward, clip.segmentize(.2)).bounds
        ax.set(xlim=(xmin, xmax), ylim=(ymin, ymax), aspect="equal")
        ax.set_xticks([])
        ax.set_yticks([])
        size = (xmax-xmin)/5
        length = 10**math.floor(math.log10(size))
        y = ymin+(ymax-ymin)*.05
        x = xmin+(xmax-xmin)*.05
        ax.plot([x,x+length],[y,y],color="#263f4d",lw=2)
        ax.text(x,y+(ymax-ymin)*.015,f"{length/1000:g} km (grid)",fontsize=6)

    areas = {"overview": bounds, **{key: REGIONS[key] for key in
              ("Shandong", "Bohai", "Yangtze-estuary")}}
    for name, w in areas.items():
        fig, axes = plt.subplots(1,2,figsize=(12,6),layout="constrained")
        for ax, layers, title in zip(axes, (old,new), ("Existing Natural Earth-derived map", mode)):
            draw(ax,layers,w)
            ax.set_title(title)
        for row in report["comparison"].get(name, {}).values():
            for key, ax in zip(("old_to_candidate","candidate_to_old"),axes):
                stat = row.get(key)
                if stat:
                    x,y = forward(*stat["max_lonlat"])
                    ax.scatter(x,y,marker="x",color="#a32730",s=22)
                    ax.annotate(f"{stat['max_m']/1000:.1f} km",(x,y),xytext=(5,7),
                                textcoords="offset points",fontsize=7)
        fig.suptitle(f"{name} | 2026-11-30 | equal scale | LCC 105E | land, coast, lakes, rivers")
        fig.savefig(out / f"compare-{name}.png",dpi=150)
        plt.close(fig)
    labels = ("land","coast","rivers","lakes")
    fig, axes = plt.subplots(2,2,figsize=(12,9),layout="constrained")
    for ax,key in zip(axes.flat,labels):
        draw(ax,new,bounds,key)
        ax.set_title("Land + islands" if key=="land" else key)
    fig.suptitle(f"{mode} | 2026-11-30 | LCC 105E | individual layers")
    fig.savefig(out/"candidate-layers.png",dpi=150)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--gshhg", type=Path)
    source.add_argument("--gshhg-wheel", type=Path)
    source.add_argument("--gshhg-l1", type=Path, help="L1 archive from recover_gshhg_l1.py")
    source.add_argument("--ne-land", type=Path)
    source.add_argument("--land-geojson", type=Path,
                        help="Physical marine land polygons, including the adjacent land across the window")
    parser.add_argument("--land-crs", help="Source CRS from the provider metadata, e.g. EPSG:4490")
    parser.add_argument("--rivers", type=Path)
    parser.add_argument("--lakes", type=Path)
    parser.add_argument("--bounds", type=float, nargs=4, default=WINDOW)
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    if not (-180 <= args.bounds[0] < args.bounds[2] <= 180 and
            -85 <= args.bounds[1] < args.bounds[3] <= 85):
        parser.error("bounds must be west south east north in CRS84")
    if bool(args.land_geojson) != bool(args.land_crs):
        parser.error("--land-geojson and --land-crs must be provided together")
    build(args)


if __name__ == "__main__":
    main()










