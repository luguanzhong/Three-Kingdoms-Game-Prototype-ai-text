"""Check P1 source geometry, GeoPackage layers, local tiles and preserved M0.1 evidence."""
import argparse
from collections import defaultdict
import csv
import json
from math import ceil
from pathlib import Path

import shapely as s
from shapely.geometry import shape

from h49_water import NE_SHAS, length_km, save, sha
from hydro_match import H49_FOOTPRINT
from network import build_graph, load_rivers
from quality_overlay import layer


def read(path):
    return json.loads(path.read_bytes())


def protect(workspace,project,private):
    manifest=read(private.parent/"recovery/manifest.json")
    for rel,digest in manifest["original_official_sha256"].items():
        assert sha(project/rel)==digest, rel
    for rel,digest in manifest["prior_output_sha256"].items():
        assert sha(workspace/rel)==digest, rel
    for kind,digest in NE_SHAS.items():
        assert sha(workspace/"work/m01/raw"/(kind+"s.zip"))==digest
    assert manifest["status_and_hash_roundtrip"]
    return len(manifest["prior_output_sha256"])


def tile_audit(out,reaches,water):
    root=out/"preview/tiles"
    index=read(root/"index.json")
    report=read(out/"p1-tiles-audit.json")
    by_layer=defaultdict(set)
    for level,group in index["levels"].items():
        for key,info in group["tiles"].items():
            path=root/level/(key+".js")
            assert path.stat().st_size==info["bytes"] and sha(path)==info["sha256"]
            content=path.read_text(encoding="utf-8")
            prefix="window.receiveP1Tile("
            data=json.loads(content[len(prefix):].rstrip().removesuffix(");"))
            assert data[:2]==[level,key]
            for layer_name,rows in data[2].items():
                for oid,geometry in rows:
                    assert oid in index["catalog"] and geometry
                    if level=="fine":
                        by_layer[layer_name].add(oid)
    assert by_layer["rivers"]==reaches and by_layer["surfaces"]==water
    assert report["max_cross_tile_line_hausdorff_m"]["fine"]<=.005
    return {"independently_checked_tile_files":sum(len(d["tiles"]) for d in index["levels"].values()),
            "fine_reach_ids":len(by_layer["rivers"]),"fine_water_ids":len(by_layer["surfaces"]),
            "max_line_drift_m":report["max_cross_tile_line_hausdorff_m"]["fine"],
            "max_area_difference_m2":report["max_area_reconstruction_m2"]["fine"]}


def source_geometry(out,private):
    candidate=out/"荆楚-P1-候选水系.gpkg"
    model,_=load_rivers(private.parent/"raw")
    expected,*_=build_graph(model)
    reaches={}
    outside=0.0
    for g,a in layer(candidate,"river_reaches",["reach_id"]):
        name=a["reach_id"]
        assert g.equals_exact(expected[name]["geometry"],1e-12)
        reaches[name]=g
        outside+=length_km(g.difference(H49_FOOTPRINT))
    assert reaches.keys()==expected.keys()
    source=read(private.parent/"derived/esa-water.geojson")
    waters={f["id"]:shape(f["geometry"]) for f in source["features"]}
    confirmed=set()
    for key in ("lake_surfaces","river_water_surfaces","unclassified_water"):
        for g,a in layer(candidate,key,["surface_id"]):
            ident=a["surface_id"]
            assert s.equals(g,waters[ident])
            assert ident not in confirmed
            confirmed.add(ident)
    assert confirmed==waters.keys()
    return reaches.keys(),confirmed,outside


def sample_stats(out,private):
    samples=defaultdict(list)
    with (private/"p1-directional-samples.csv").open(encoding="utf-8-sig",newline="") as stream:
        for row in csv.DictReader(stream):
            samples[row["comparison"],row["direction"]].append(float(row["metres"]))
    audited=read(out/"p1-audit.json")
    compared=0
    for name,stats in audited["comparisons"].items():
        for key,slug in (("h49_vs_p1","H49"),("ne_r1_vs_p1","NE-R1")):
            if not stats[key]:
                continue
            for d in ("official_to_r1","r1_to_official"):
                values=sorted(samples[slug+"/"+name,d])
                row=stats[key][d]
                assert len(values)==row["n"] and values[-1]==row["max_m"]
                assert values[ceil(.95*len(values))-1]==row["p95_m"]
                assert "max_lonlat" not in row and "nearest_lonlat" not in row
                compared+=1
    assert compared==len(samples)
    return {"compared_directions":compared,"directional_sample_rows":sum(map(len,samples.values()))}


def main(out,private,project,workspace):
    known=protect(workspace,project,private)
    reaches,waters,outer=source_geometry(out,private)
    statistics=tile_audit(out,set(reaches),waters)
    samples=sample_stats(out,private)
    browser=(private.parent/"browser-check.txt").read_text(encoding="utf-8").strip()
    assert browser=="PASS zoom pan toggle query tiles"
    result={"protected_M01_artifacts":known,"source_fidelity_reaches":len(reaches),
            "source_fidelity_surfaces":len(waters),"candidate_network_length_outside_H49_km":outer,
            "tiles":statistics,"measurements":samples,
            "browser":browser,"certified_independent_controls":0}
    save(out/"P1专项验证.json",result)
    print("PASS",result,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("out","private","project","workspace"):
        p.add_argument(name,type=Path)
    a=p.parse_args()
    main(a.out,a.private,a.project,a.workspace)
