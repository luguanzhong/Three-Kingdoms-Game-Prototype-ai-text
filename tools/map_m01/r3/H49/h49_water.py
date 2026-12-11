"""R3 H49 supplement: verify a new official sheet and compare named local water features."""
import argparse
from collections import Counter
import csv
from hashlib import file_digest, sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import pyogrio
from pyproj import Geod, __proj_version__
from pyproj.transformer import AreaOfInterest, TransformerGroup
import shapefile
import shapely as s
from shapely.geometry import box, shape
from shapely.ops import transform

from build_basemap import collect, parts, projectors
from office_inventory import safe_path
from official_calibration import (
    PIPELINE, directed, explicit_conversion, frame_for, verify_crs,
)

R1_SHA = "02d505c9ce1205487f91c08d71f782b1e8244375b91d8fc6a24e4d6ba503ebbb"
WINDOW = (111.3, 28.4, 113.75, 30.45)
LAKE_DETAIL = (111.77, 28.62, 113.34, 29.63)
GEOD = Geod(ellps="WGS84")
# The official identifier is checked alongside the name and feature class.
# Natural Earth identifiers refer to its attributes, not to the FileGDB.
TARGETS = {
    "洞庭湖": ("lake", "FG03841L", "Q216083"),
    "湘江": ("river", "FG080003", "Q831884"),
    "沅江（沅水）": ("river", "FG030003", "Q1063190"),
    "资水": ("river", "FG060004", None),
    "澧水": ("river", "FG010004", None),
    "长江（下荆江一带）": ("river", "FB010001", "Q5413"),
    "汨罗江": ("river", "FG130005", None),
    "新墙河": ("river", "FG140005", None),
    "松滋河": ("river", "FG100005", None),
    "虎渡河": ("river", "FG110005", None),
    "华容河": ("river", "FB010456", None),
    "洪湖（区域对照）": ("lake", "FB01623L", "Q5895614"),
}
OFFICIAL_NAMES = {"沅江（沅水）": "沅江", "长江（下荆江一带）": "长江", "洪湖（区域对照）": "洪湖"}
NE_ALIASES = {
    "资水": {"资水", "资江", "Zi", "Zi Shui"},
    "澧水": {"澧水", "澧江", "Li Shui", "Lishui"},
    "汨罗江": {"汨罗江", "Miluo", "Miluo Jiang"},
    "新墙河": {"新墙河", "Xinqiang"},
    "松滋河": {"松滋河", "Songzi"},
    "虎渡河": {"虎渡河", "Hudu"},
    "华容河": {"华容河", "Huarong"},
}
LAYER_KIND = {"lake": "Polygon", "river": "LineString"}
NE_SHAS = {
    "lake": "0803a06f9c3cb4671d89b68c48b142aad9366ba40f665245e12a913fbc61722a",
    "river": "ded71b01870855ccfe19b51f2ec14c9bb48fae23c0e9f3c11974d426433b5c38",
}


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf-8")


def verify_zip(archive, name):
    invalid = archive.testzip()
    if invalid is not None:
        raise ValueError(f"{name}: CRC failure at {invalid}")


def extract_sheet(path, directory):
    with ZipFile(path) as outer:
        verify_zip(outer, path.name)
        member, = [n for n in outer.namelist() if Path(n).name.lower() == "h49.gdb.zip"]
        payload = outer.read(member)
        external = {"file": path.name, "size_bytes": path.stat().st_size, "sha256": sha(path),
                    "crc": "passed", "members": outer.namelist()}
    with ZipFile(BytesIO(payload)) as inner:
        verify_zip(inner, member)
        inventory = {"file": member, "size_bytes": len(payload),
                     "sha256": sha256(payload).hexdigest(), "crc": "passed",
                     "members": [dict(path=item.filename, size_bytes=item.file_size,
                                      crc32=f"{item.CRC:08x}") for item in inner.infolist()],
                     "separate_document_members": [
                         n for n in inner.namelist() if Path(n).suffix.lower() in
                         (".pdf", ".txt", ".doc", ".docx", ".xml", ".prj")]}
        if any(not safe_path(n).parts for n in inner.namelist()):
            raise ValueError("Empty archive member path")
        for item in inner.infolist():
            target = directory / safe_path(item.filename)
            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(inner.read(item))
    gdb, = [p for p in directory.rglob("*.gdb") if any(p.glob("*.gdbtable"))]
    if gdb.stem.upper() != "H49":
        raise ValueError("Unexpected grid sheet")
    return gdb, {"outer": external, "inner": inventory, "driver": "OpenFileGDB"}


def read_layer(gdb, name, report):
    info = pyogrio.read_info(gdb, layer=name)
    crs = verify_crs(info["crs"])
    columns = [key for key in ("GB", "HYDC", "NAME", "PERIOD", "CLASS")
               if key in info["fields"]]
    meta, ids, wkb, arrays = pyogrio.raw.read(
        gdb, layer=name, columns=columns, return_fids=True)
    rows = [(int(fid), dict(zip(meta["fields"], attrs)), geom)
            for fid, attrs, geom in zip(ids, zip(*arrays), wkb)]
    report[name] = {
        "geometry": info["geometry_type"], "feature_count": info["features"],
        "bounds_native": info["total_bounds"], "native_wkt": info["crs"],
        "parsed_crs_name": crs.name, "recognized_epsg": crs.to_epsg(),
        "fields": info["fields"].tolist(), "layer_metadata": info["layer_metadata"],
        "code_counts": dict(Counter(str(r["GB"]) for _, r, _ in rows if "GB" in r)),
        "period_not_null": sum(r.get("PERIOD") is not None for _, r, _ in rows),
        "missing_wkb_count": sum(g is None for _, _, g in rows),
    }
    return rows


def natural_earth(path):
    with ZipFile(path) as archive:
        verify_zip(archive, path.name)
        shp, = [n for n in archive.namelist() if n.endswith(".shp")]
        with shapefile.Reader(shp=BytesIO(archive.read(shp)),
                              dbf=BytesIO(archive.read(shp[:-4] + ".dbf")),
                              encoding="utf-8") as reader:
            for row in reader.iterShapeRecords(bbox=WINDOW):
                a = row.record.as_dict()
                yield row.record.oid, a, shape(row.shape.__geo_interface__)


def official_match(row, name, kind, ident):
    return (row.get("NAME") == OFFICIAL_NAMES.get(name, name) and row.get("HYDC") == ident
            and row.get("GB") in ((230101,) if kind == "lake" else (210101, 210400)))


def ne_match(row, name, ident):
    if ident:
        return row.get("wikidataid") == ident
    return any(str(row.get(k, "")).casefold() in {a.casefold() for a in NE_ALIASES[name]}
               for k in ("name", "name_en", "name_zh", "name_alt"))


def area_km2(geom):
    return sum(abs(GEOD.geometry_area_perimeter(s.orient_polygons(p))[0])
               for p in parts(geom, "Polygon")) / 1e6


def length_km(geom):
    return sum(GEOD.line_length(*line.xy) for line in parts(geom, "LineString")) / 1e3


def geomeasure(g, kind):
    return area_km2(g) if kind == "lake" else length_km(g)


def verify_candidate_attribution(named, aggregate, kind):
    """The source has names; R1 fine has unioned geometry without those attributes."""
    if named.is_empty:
        return None
    # Localize the verification around the named footprint before buffering.
    local = aggregate.intersection(box(*named.bounds).buffer(.002))
    if kind == "lake":
        missed = area_km2(named.difference(local))
        fraction = 1 - missed / area_km2(named)
    else:
        # ~1 mm in this region, only to account for noding roundoff.
        missed = length_km(named.difference(local.buffer(1e-8)))
        fraction = 1 - missed / length_km(named)
    if fraction < .99999:
        raise ValueError(f"Named source does not match the protected R1 fine: {fraction:g}")
    return {"coverage_fraction": fraction, "uncovered_km_or_km2": missed}


def compare_pair(reference, candidate, kind, writer, name):
    forward, inverse = projectors()
    if kind == "lake":
        a, b = reference.boundary, candidate.boundary
    else:
        a, b = s.line_merge(reference), s.line_merge(candidate)
    output = {
        "geometry": "lake water surface boundary" if kind == "lake" else "nominal river centreline network",
        "official_to_r1": directed(a, b, forward, inverse, writer, (name, "official_to_r1")),
        "r1_to_official": directed(b, a, forward, inverse, writer, (name, "r1_to_official")),
    }
    if kind == "lake":
        overlap = area_km2(reference.intersection(candidate))
        official_only = area_km2(reference.difference(candidate))
        r1_only = area_km2(candidate.difference(reference))
        output.update(official_km2=area_km2(reference), r1_named_km2=area_km2(candidate),
                      intersection_km2=overlap, official_only_km2=official_only, r1_named_only_km2=r1_only,
                      intersection_per_union=overlap / (overlap + official_only + r1_only))
    else:
        output.update(official_named_km=length_km(a), r1_named_km=length_km(b))
        am, bm = (transform(forward, g) for g in (a, b))
        output["line_coverage_within_lcc_buffer"] = {}
        for kilometres in (2, 10):
            coverage = {}
            for label, source, target, total in (
                ("official", am, bm, output["official_named_km"]),
                ("r1", bm, am, output["r1_named_km"]),
            ):
                covered = source.intersection(target.buffer(kilometres * 1000))
                covered_km = length_km(transform(inverse, covered))
                coverage[label] = {"km": covered_km, "fraction": min(1, covered_km / total)}
            output["line_coverage_within_lcc_buffer"][str(kilometres)] = coverage
    return output


class SampleLogger:
    def __init__(self, writer):
        self.writer = writer
        self.coverage = Counter()

    def writerow(self, row):
        self.writer.writerow(row)
        gt = float(row[-1])
        for band in (2, 10):
            if gt > band * 1000:
                self.coverage[tuple(row[:2]) + (band,)] += 1


def build(args):
    work = args.private
    work.mkdir(parents=True, exist_ok=False)
    args.out.mkdir(parents=True, exist_ok=True)
    gdb, archives = extract_sheet(args.archive, work / "extract")
    locked_inputs = {"r1": sha(args.r1), "river": sha(args.rivers), "lake": sha(args.lakes)}
    if locked_inputs != {"r1": R1_SHA, **NE_SHAS}:
        raise ValueError(f"R1 or Natural Earth provenance differs: {locked_inputs}")
    data = json.loads(args.r1.read_bytes())
    aggregated = {"river": shape(data["levels"]["fine"]["rivers"]),
                  "lake": shape(data["levels"]["fine"]["lakes"])}
    window = box(*WINDOW)
    census = {}
    official = {name: read_layer(gdb, name, census) for name in ("HYDA", "HYDL", "HYDP", "AANP")}
    prov = {"archives": archives, "layers": census, "gdb_layers": pyogrio.list_layers(gdb).tolist(),
            "extent_cgcs2000_lonlat": frame_for("H49").bounds,
            "locked_inputs": locked_inputs, "pyogrio": pyogrio.__version__,
            "gdal": pyogrio.__gdal_version__, "shapely": s.__version__, "proj": __proj_version__}
    op = TransformerGroup("EPSG:4490", "OGC:CRS84", always_xy=True,
                          area_of_interest=AreaOfInterest(*WINDOW), allow_ballpark=False)
    prov["conversion"] = {"strict_catalogue_operations": [{
        "description": t.description, "accuracy_m":t.accuracy} for t in op.transformers],
        "used_pipeline": PIPELINE, "height_input_m": 0,
        "limits": "ellipsoid-only comparison. No local frame alignment or epoch correction."}
    save(args.out / "h49-inventory.json", prov)

    convert = explicit_conversion()
    sources = {"river": list(natural_earth(args.rivers)), "lake": list(natural_earth(args.lakes))}
    matched = {}
    visuals = {}
    with (work / "h49-samples.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["feature", "direction", "lon_deg", "lat_deg",
                         "nearest_lon_deg", "nearest_lat_deg", "distance_ground_m"])
        logger = SampleLogger(writer)
        for name, (kind, ident, ne_id) in TARGETS.items():
            layer = "HYDA" if kind == "lake" else "HYDL"
            raw = [(fid, a, s.from_wkb(g)) for fid, a, g in official[layer]
                   if g is not None and official_match(a, name, kind, ident)]
            official_geometry, repaired = collect(
                (transform(convert, g if g.is_valid else s.make_valid(g)) for _, _, g in raw),
                window, LAYER_KIND[kind])
            near = [(fid,a,g) for fid,a,g in sources[kind] if ne_match(a,name,ne_id)]
            named_geometry, ne_repairs = collect((g for _,_,g in near), window, LAYER_KIND[kind])
            river_surface = []
            if kind == "river":
                river_surface = [transform(convert, s.make_valid(s.from_wkb(g)))
                                 for _,a,g in official["HYDA"] if g and
                                 a.get("NAME")==OFFICIAL_NAMES.get(name, name) and a.get("HYDC")==ident and
                                 a.get("GB")==210101]
            exclusion = Counter(str(a.get("HYDC"))
                                for _,a,_ in official[layer] if a.get("NAME")==OFFICIAL_NAMES.get(name,name)
                                and a.get("HYDC")!=ident)
            row = {"official_hydc": ident, "official_layer": layer,
                   "matching_official_fids": [fid for fid,_,_ in raw],
                   "official_codes_before_window_clip": dict(Counter(str(a["GB"]) for _,a,_ in raw)),
                   "official_invalid_source_features": sum(not g.is_valid for _,_,g in raw),
                   "invalid_after_conversion_repaired": repaired,
                   "same_name_other_codes_excluded": dict(exclusion),
                   "r1_trace": verify_candidate_attribution(named_geometry, aggregated[kind],kind),
                   "named_ne_features": [
                       {k: a.get(k) for k in ("name","name_en","name_zh","wikidataid","rivernum")}
                       | {"record_oid":fid} for fid,a,_ in near ],
                   "ne_repairs":ne_repairs}
            if kind == "river":
                row["official_hyda_surface_km2_context_only"] = area_km2(
                    collect(river_surface,window,"Polygon")[0])
            if not official_geometry.is_empty and not named_geometry.is_empty:
                row.update(compare_pair(official_geometry,named_geometry,kind,logger,name))
                for direction in ("official_to_r1","r1_to_official"):
                    row[direction]["samples_over_2_km"] = logger.coverage[(name,direction,2)]
                    row[direction]["samples_over_10_km"] = logger.coverage[(name,direction,10)]
                row["match_status"] = ("same named lake system, footprint equivalence not assumed" if kind=="lake"
                                       else "same named identity and study window; nearest point is not surveyed correspondence")
            else:
                row["match_status"] = "no comparable named R1 feature in window" if named_geometry.is_empty else "no official feature in window"
                row["extent_only_km_or_km2"] = geomeasure(official_geometry,kind)
                row.update(official_to_r1=None,r1_to_official=None)
            visuals[name] = (kind, official_geometry, named_geometry)
            matched[name] = row
    lake = visuals["洞庭湖"][1]
    contextual_water = []
    for fid,a,g in sources["lake"]:
        if a.get("name") or a.get("name_zh"):
            continue
        candidate = g.intersection(box(*LAKE_DETAIL))
        if candidate.is_empty:
            continue
        contextual_water.append((fid, candidate))
    contextual = [{"ne_record_oid":fid,"area_in_detail_km2":area_km2(g),
                   "overlap_with_official_Lake_km2":area_km2(g.intersection(lake))}
                  for fid,g in contextual_water]
    annotation = []
    for fid,attrs,raw in official["AANP"]:
        if attrs.get("NAME") == "洞庭湖" and raw:
            p = transform(convert,s.from_wkb(raw))
            annotation.append({"fid":fid,"class":attrs["CLASS"],
                              "inside_official_lake":lake.covers(p),
                              "inside_r1_named_lake":visuals["洞庭湖"][2].covers(p),
                              "inside_ne_unnamed_context":[i for i,g in contextual_water if g.covers(p)]})
    save(args.out / "h49-water-metrics.json", {
        "sheet": "H49", "study_window_crs84": WINDOW, "detail_window_crs84": LAKE_DETAIL,
        "sample_spacing_lcc_m": 1000,
        "distance": "nearest point selected in R3 LCC, distance measured on WGS84 geodesic",
        "area_length": "WGS84 ellipsoidal polygon area with holes and line length",
        "accuracy_claim": "cross-dataset agreement only",
        "lake_annotation_check":annotation, "named_results":matched,
        "unnamed_ne_water_context_not_used_in_metrics":contextual,
        "source_absence_rule":"only no comparable named feature in this source/window; anonymous geometries remain unclassified",
        "source_input_sha256":locked_inputs})
    from plot_h49 import plot
    plot(work, args.out, visuals, matched, contextual_water, WINDOW, LAKE_DETAIL)
    print("Verified H49", archives["outer"]["sha256"], "named results",
          sum(r["official_to_r1"] is not None for r in matched.values()), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "r1", "rivers", "lakes", "private", "out"):
        cli.add_argument("--" + name, type=Path, required=True)
    build(cli.parse_args())
