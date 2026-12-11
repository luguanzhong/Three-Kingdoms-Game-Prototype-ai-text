"""Verify stored R3 control evidence, the new water diagnosis and the live Tk recheck."""
from collections import Counter, defaultdict
import argparse
import csv
from hashlib import file_digest
from html.parser import HTMLParser
import json
from math import ceil, isclose
from pathlib import Path
from statistics import median
from urllib.parse import unquote, urlsplit

from PIL import Image
from pyproj import Geod

R1_SHA = "02d505c9ce1205487f91c08d71f782b1e8244375b91d8fc6a24e4d6ba503ebbb"
TILE_SHA = "ef05b5fdc090622cac7d3f4b4d0274d1e4c673f99a276193a803c0731fb17795"
H49_SHA = "959a2f9d687f726e7c3d93b4f6db746ddab30b8daa474567dd57616845642acd"
GEOD = Geod(ellps="WGS84")
GOALS = {"overview":150,"medium":100,"fine":100,"continuous_pan":50,"continuous_zoom":100}


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    with path.open("rb") as file:
        return file_digest(file,"sha256").hexdigest()


def moments(rows):
    ordered = sorted(rows)
    return {"n":len(rows), "median":median(rows),
            "p95":ordered[ceil(.95*len(rows))-1], "maximum":ordered[-1]}


def controls(detail_path, summary_path):
    detail, summary = read(detail_path), read(summary_path)
    assert detail["independent_validation_count"] == 0 and detail["fitting_count"] == 0
    zones = {}
    seen = set()
    for name, bucket in detail["sections"].items():
        accepted = []
        reasons = Counter()
        assert len(bucket["sections"]) == 24 and bucket["certified_controls"] == 0
        for row in bucket["sections"]:
            assert row["section"] not in seen and len(row["endpoints_crs84"]) == 2
            seen.add(row["section"])
            for key, source in row["data"].items():
                if "ground_delta_m" in source:
                    measured = GEOD.inv(*row["official_center_crs84_approx"],*source["xy"])[2]
                    assert isclose(measured,source["ground_delta_m"],abs_tol=1e-5)
            diagnostic = all(row["data"][k]["intersection_count"]==1 and
                             row["data"][k]["angle_degrees"] is not None and
                             row["data"][k]["angle_degrees"]<=35
                             for k in ("official","R1","NE"))
            assert diagnostic == row["credible_geometry_match"]
            if diagnostic:
                accepted.append(row)
            else:
                for key in ("official","R1","NE"):
                    if row["data"][key]["status"] != "单交点且切向相容":
                        reasons[f"{key} {row['data'][key]['status']}"] += 1
        stats = None
        if accepted:
            m = moments([r["data"]["R1"]["ground_delta_m"] for r in accepted])
            stats = {k:round(v,3) for k,v in m.items()}
            recorded = summary["sections_summary"][name]["diagnostic_distances"]
            assert stats["maximum"] == recorded["max_m"] and stats["p95"] == recorded["p95_m"]
        assert len(accepted)==bucket["geometrically_matching_three_sources"]
        zones[name] = {"attempted":24, "compatible_geometry":len(accepted),"stats_r1_m":stats,
                       "cross_section_ids":[r["section"] for r in accepted],
                       "rejection_reason_counts_by_source":dict(reasons),"independent_controls":0}
    assert len(seen)==168 and sum(z["compatible_geometry"] for z in zones.values())==23
    return {"purpose":"diagnostic transect re-verification; no fitting or certification",
            "input_sha256":sha(detail_path),"trials":len(seen),"geometrically_comparable":23,
            "independent_controls":0,"fitted_controls":0,"zones":zones}


def bench(original, current):
    a,b = read(original),read(current)
    assert a["environment"]==b["environment"]
    out = {}
    for name,target in GOALS.items():
        evaluations = []
        for run in (a,b):
            m=moments([r["ms"] for r in run["raw"][name]])
            result=run["results"][name]
            assert m["n"]==36 and round(m["median"],3)==result["median_ms"]
            assert m["p95"]==result["p95_ms"] and m["maximum"]==result["max_ms"]
            evaluations.append({"median_ms":round(m["median"],3),"p95_ms":m["p95"],
                                "max_ms":m["maximum"],"median_target_met":m["median"]<=target})
        out[name]={"target_ms":target,"initial":evaluations[0],"confirmation":evaluations[1]}
    assert b["startup"]["first_full_view"]["new_tile_reads"]==99
    assert b["startup"]["cache_repeat_full_view"]["new_tile_reads"]==0
    assert b["startup"]["cache_repeat_full_view"]["cache_hits"]==99
    return {"scenario_frames":36,"scenarios":out,"startup":b["startup"],
            "memory_mib":b["memory_mib"],"cache":b["cache"],"environment":b["environment"]}


class ImageLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links=[]

    def handle_starttag(self, tag, attrs):
        if tag=="img":
            self.links.append(dict(attrs)["src"])


def water(out, private, old):
    stats=read(out/"water-identity.json")
    assert sha(old)==stats["baseline_h49_metrics_sha256"]
    assert all(stats["initial_and_r1_water_identical_by_level"].values())
    assert stats["build"]["lake"]["raw_vs_r1_fine"]["symmetric_difference_km2"]==0
    assert set(stats["build"]["river"]["raw_vs_r1_fine"].values())=={0}
    assert set(stats["lake_objects"])=={"584","644","650","725"}
    rr=stats["named_river_coverage"]
    assert rr["资水"]["window_oids"]==[] and rr["澧水"]["window_oids"]==[]
    assert rr["资水"]["out_of_window_alias_hits"]["68"]["dbf"]["name_zh"]=="子曲"
    assert set(rr["长江（下荆江一带）"]["window_oids"])=={745,763}
    assert rr["沅江（沅水）"]["within_window_by_source_class_km"]["Lake Centerline"]>140
    assert {tuple(r["lake_oids_containing_point"]) for r in stats["anchor_checks"]
            if "沉积岩芯点" in r.get("limit","")}=={(644,)}
    assert stats["new_lake_comparisons"]["parts_vs_fg03841l"]["ne_oid"]==[650,644]
    rows=defaultdict(list)
    with (private/"identity-samples.csv").open(encoding="utf-8-sig",newline="") as f:
        for row in csv.DictReader(f):
            rows[row["comparison"],row["direction"]].append(float(row["distance_m"]))
    assert len(rows)==8
    for (name, direction), distances in rows.items():
        result=stats["new_lake_comparisons"][name]["results"][direction]
        m=moments(distances)
        assert (m["n"],m["p95"],m["maximum"])==(result["n"],result["p95_m"],result["max_m"])
    view=ImageLinks()
    view.feed((out/"水系逐对象对照.html").read_text(encoding="utf-8"))
    assert len(view.links)==2
    for src in view.links:
        assert not urlsplit(src).scheme
        link=(out/unquote(src)).resolve()
        assert link.parent==private.resolve()
        with Image.open(link).convert("RGB") as image:
            assert image.width==1950 and len(image.getcolors(1_000_000))>500
    return {"lake_objects":4,"river_objects":6,"new_comparisons":4,
            "new_directional_samples":sum(map(len,rows.values())),"local_images":2}


def main(project,workspace):
    prior=workspace/"outputs/M01-R3"
    current=prior/"水系与综合验收"
    r1=workspace/"outputs/M01-R12/candidate-r1.json"
    archive=project/"地图/地图参考/H49.zip"
    assert sha(r1)==R1_SHA and sha(prior/"tiles/index.json")==TILE_SHA and sha(archive)==H49_SHA
    provenance=read(prior/"build-provenance.json")
    for name,h in provenance["deliverable_checksums"].items():
        assert sha(prior/name)==h, name
    seam=read(current/"tile-seams-confirmation.json")
    assert seam==read(prior/"tile-seams.json")
    assert sum(z["tiles"] for z in seam.values())==5721
    data={
        "protected_hashes":{"r1":R1_SHA,"index":TILE_SHA,"H49":H49_SHA},
        "verified_prior_evidence_files":len(provenance["deliverable_checksums"]),
        "controls":controls(workspace/"work/m01-r3/restricted/control-sections.json",
                            prior/"controls-summary.json"),
        "water":water(current,workspace/"work/m01-r3-h49/restricted/identity",
                      prior/"H49/h49-water-metrics.json"),
        "render":{"tests_passed":11,"rechecked_tiles":5721,
                  "max_claim":"No fill mismatch over 5 mm and no unpaired line endpoints in grid",
                  "performance":bench(prior/"perf-r3.json",current/"perf-r3-confirmation.json")}
    }
    assert "Ran 11 tests" in (current/"tile-tests-confirmation.log").read_text(encoding="utf-8")
    assert (current/"tile-tests-confirmation.log").read_text(encoding="utf-8").rstrip().endswith("OK")
    (current/"verification.json").write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",
                                             encoding="utf-8")
    print("PASS preserved hashes, 168 sections, 23 geometric checks, 11 renderer tests, 180 live frames.")
    print("PASS water provenance, independent identity anchors, new samples and two offline figures.")


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("project",type=Path)
    cli.add_argument("workspace",type=Path)
    opts=cli.parse_args()
    main(opts.project,opts.workspace)
