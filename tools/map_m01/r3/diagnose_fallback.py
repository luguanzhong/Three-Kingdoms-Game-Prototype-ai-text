"""Replay the unchanged R1 display path to attribute each fallback."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path

from shapely.geometry import Polygon, box, shape
from shapely.validation import explain_validity

from build_basemap import parts, projectors
from revise_basemap import contacts, ring_candidate


def replay(polygons,bounds,tolerance,forward):
    frame=box(*bounds).boundary
    before=contacts(polygons)
    anchored={i for pair in before for i in pair}
    reasons={}
    context={}
    result=[]
    for i,p in enumerate(polygons):
        if i in anchored:
            result.append(p)
            continue
        rings=[ring_candidate(r,bounds,tolerance,forward) for r in (p.exterior,*p.interiors)]
        q=Polygon(rings[0],rings[1:]) if all(len(r)>=4 for r in rings) else Polygon()
        if q.is_empty:
            reason="collapsed_hole_ring" if any(len(r)<4 for r in rings[1:]) else "collapsed_exterior_ring"
        elif not q.is_valid:
            reason="invalid_after_simplification:"+explain_validity(q).split("[",1)[0]
        elif len(q.interiors)!=len(p.interiors):
            reason="changed_hole_count"
        else:
            reason=None
        if reason:
            reasons[i]=reason
            x0,y0,x1,y1=p.bounds
            a,b=forward(x0,y0),forward(x1,y1)
            value=math.hypot(a[0]-b[0],a[1]-b[1])
            context[i]={"diagonal_le_tolerance":value<=tolerance,"frame_touch":p.intersects(frame)}
        result.append(p if reason else q)
    while after := contacts(result)-before:
        for i in {v for pair in after for v in pair}:
            reasons.setdefault(i,"new_contact_or_overlap")
            context.setdefault(i,{"frame_touch":polygons[i].intersects(frame)})
            result[i]=polygons[i]
    return result,reasons,context,anchored


def main(source, report, out):
    m=json.loads(source.read_text(encoding="utf-8-sig"))
    expected=json.loads(report.read_text(encoding="utf-8-sig"))
    ids=m["component_ids"]
    parent=list(parts(shape(m["levels"]["fine"]["land"]),"Polygon"))
    forward,_=projectors()
    output={}
    for label in ("medium","overview"):
        old=expected["levels"][label]
        parent,reasons,context,anchored=replay(parent,m["bounds"],old["tolerance_projected_m"],forward)
        assert {ids[i] for i in reasons}==set(old["fallback_ids"])
        actual=list(parts(shape(m["levels"][label]["land"]),"Polygon"))
        assert len(actual)==len(parent) and all(a.equals_exact(b,0) for a,b in zip(parent,actual))
        output[label]={
            "total":len(reasons),"primary_counts":dict(Counter(reasons.values())),
            "frame_touch_among_fallbacks":sum(v.get("frame_touch",False) for v in context.values()),
            "diagonal_le_tolerance_among_fallbacks":sum(v.get("diagonal_le_tolerance",False) for v in context.values()),
            "frame_touch_in_parent_path":sum(p.intersects(box(*m["bounds"]).boundary) for p in parent),
            "preexisting_contact_anchors":len(anchored),
            "components":{ids[i]:[""+cause,context[i]] for i,cause in reasons.items()},
            "matches_R1_geometry_and_ids":True,
        }
        print(label,output[label]["total"],output[label]["primary_counts"],flush=True)
    out.write_text(json.dumps(output,ensure_ascii=False,separators=(",",":")),encoding="utf-8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("topology",type=Path)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    main(a.source,a.topology,a.output)
