"""Tile fixtures, seam audit, and protected candidate ID verification."""
from collections import defaultdict
import argparse
import hashlib
import json
import math
from pathlib import Path
import tempfile
import unittest

from pyproj import Geod
from shapely.geometry import LineString, Polygon, box
from shapely.ops import transform, unary_union

from render_projection import forward,inverse
from tile_build import R1_HASH, bounds_of, line_owner, tile_parts, visual_land
from tile_view import Camera, CanvasMap, TileStore

LAND={"land","lakes"}


def coords(values):
    return list(zip(values[::2],values[1::2]))


def merge_spans(spans):
    out=[]
    for low,high in sorted(spans):
        if high<=low:
            continue
        if out and low<=out[-1][1]:
            out[-1][1]=max(out[-1][1],high)
        else:
            out.append([low,high])
    return out


def symmetric_gap(a,b):
    # Sweep start/end events to find metre-length covered by only one side.
    events=defaultdict(int)
    for tag,rows in ((1,merge_spans(a)),(2,merge_spans(b))):
        for low,high in rows:
            events[low]^=tag
            events[high]^=tag
    state=0
    last=0
    bad=0
    for position,flag in sorted(events.items()):
        if state in (1,2):
            bad+=position-last
        state^=flag
        last=position
    return bad


def seam_key(a,b,bounds):
    w,s,e,n=bounds
    if a[0]==b[0] and a[0] in (w,e):
        return ("v",int(a[0]),int(s),1 if a[0]==w else -1),sorted((a[1],b[1]))
    if a[1]==b[1] and a[1] in (s,n):
        return ("h",int(a[1]),int(w),1 if a[1]==s else -1),sorted((a[0],b[0]))
    return None


def record_shape(level,key,kind,id,xy,side,seams,tracks,coast_edges):
    positions=coords(xy)
    i,j=map(int,key.split(","))
    bounds=bounds_of(i,j,side)
    w,s,e,n=bounds
    if not positions or not all(math.isfinite(x+y) and w-.002<=x<=e+.002 and s-.002<=y<=n+.002
                                  for x,y in positions):
        raise ValueError(f"{level}/{key}/{kind}/{id} outside cell")
    if kind in LAND:
        if len(positions)<4 or positions[0]!=positions[-1] or not Polygon(positions).is_valid:
            raise ValueError(f"{level}/{key}/{kind}/{id} invalid open/self-crossing fill")
        for a,b in zip(positions,positions[1:]):
            section=seam_key(a,b,bounds)
            if section:
                k,span=section
                seams[kind,id,*k].append(span)
    else:
        if len(positions)<2:
            raise ValueError("Invalid line")
        for a in (positions[0],positions[-1]):
            for direction,world,trans,sign,field in (
                ("v",w,s,1,0),("v",e,s,-1,0),("h",s,w,1,1),("h",n,w,-1,1)):
                if a[field]==world:
                    tracks[kind,id,direction,world,trans,tuple(a)].append(sign)
        if kind=="coast":
            for a,b in zip(positions,positions[1:]):
                section=seam_key(a,b,bounds)
                if section:
                    k,span=section
                    coast_edges[id,*k[:-1]].append(span)


def audit(package):
    data=json.loads((package/"index.json").read_bytes())
    assert data["source_sha256"]==R1_HASH
    name,length,digest=data["catalog"]
    raw=(package/name).read_bytes()
    if len(raw)!=length or hashlib.sha256(raw).hexdigest()!=digest:
        raise ValueError("Catalog checksum mismatch")
    catalogue=json.loads(raw)
    audit=json.loads((package/"build-audit.json").read_bytes())
    base={id for id,k in catalogue.items() if k=="land"}
    outcome={}
    for label,details in data["levels"].items():
        displayed=set()
        seams=defaultdict(list)
        tracks=defaultdict(list)
        coasts=defaultdict(list)
        for key,(path,length,digest) in details["tiles"].items():
            raw=(package/label/path).read_bytes()
            if len(raw)!=length or hashlib.sha256(raw).hexdigest()!=digest:
                raise ValueError(f"Checksum mismatch: {label}/{path}")
            for kind,features in json.loads(raw).items():
                for id,points in features:
                    if catalogue.get(id)!=("land" if kind=="coast" else kind):
                        raise ValueError(f"Unmapped ID {kind}/{id}")
                    if kind=="land":
                        displayed.add(id)
                    record_shape(label,key,kind,id,points,details["side_m"],seams,tracks,coasts)
        omitted=set(audit[label]["omitted_ids"].get("land",[]))
        if displayed&omitted or displayed|omitted!=base:
            raise ValueError("Render selection lost a logical ID")
        bad=[]
        for kind,id,d,x,y,sign in seams:
            if sign<0 and (kind,id,d,x,y,1) in seams:
                continue
            a=seams.get((kind,id,d,x,y,1),[])
            b=seams.get((kind,id,d,x,y,-1),[])
            gap=symmetric_gap(a,b)
            actual=coasts.get((id,d,x,y),[]) if kind=="land" else []
            natural_length=sum(r-l for l,r in merge_spans(actual))
            if gap>natural_length+.005:
                bad.append([kind,id,d,x,y,gap,natural_length])
        unpaired=defaultdict(int)
        corner=0
        same_side=defaultdict(int)
        for (kind,id,d,x,y,point),signs in tracks.items():
            along=point[1] if d=="v" else point[0]
            if along in (y,y+details["side_m"]):
                corner+=1
            elif len(set(signs))==1:
                if len(signs)%2:
                    unpaired[kind]+=1
                else:
                    same_side[kind]+=1
        outcome[label]={"tiles":len(details["tiles"]),"land_ids":len(displayed),"omitted_land":len(omitted),
                        "fill_segments":len(seams),"fill_mismatch_over_5mm":len(bad),
                        "fill_mismatch_examples":bad[:12],"line_endpoint_signatures":len(tracks),
                        "unpaired_line_endpoints_in_grid":dict(unpaired),
                        "corner_endpoint_signatures":corner,"same_side_endpoint_pairs":dict(same_side)}
    return outcome


class Fixtures(unittest.TestCase):
    def test_rectangle_crosses_tiles_without_gap(self):
        g=box(5,2,15,8)
        pieces=list(tile_parts(g,"Polygon",10))
        self.assertEqual(len(pieces),2)
        self.assertTrue(unary_union([v for _,v in pieces]).equals(g))
        overlap=pieces[0][1].intersection(pieces[1][1])
        self.assertEqual(overlap.length,6)
        self.assertEqual(overlap.area,0)

    def test_real_line_on_grid_owned_once(self):
        g=LineString([(10,2),(10,8)])
        self.assertFalse(line_owner(g,(0,0,10,10)))
        self.assertEqual(len(list(tile_parts(g,"LineString",10))),1)

    def test_cross_grid_river_reconstructs_source(self):
        g=LineString([(1,1),(13,13),(28,9)])
        paths=list(tile_parts(g,"LineString",10))
        self.assertEqual(len(paths),4)
        self.assertTrue(unary_union([v for _,v in paths]).hausdorff_distance(g)<.001)

    def test_tessellation_preserves_hole(self):
        g=Polygon([(1,1),(9,1),(9,9),(1,9)],holes=[[(2,2),(2,4),(4,4),(4,2)]])
        pieces=list(tile_parts(g,"Polygon",10))
        self.assertTrue(unary_union([v for _,v in pieces]).equals(g))
        self.assertTrue(all(not v.interiors for _,v in pieces))

    def test_bad_cells_and_cracks_rejected_by_helpers(self):
        with self.assertRaises(ValueError):
            record_shape("fine","0,0","land","id",[0,0,12,0,12,1,0,0],10,
                         defaultdict(list),defaultdict(set),defaultdict(list))
        with self.assertRaises(ValueError):
            record_shape("fine","0,0","land","id",[0,0,8,8,0,8,8,0,0,0],10,
                         defaultdict(list),defaultdict(set),defaultdict(list))
        self.assertAlmostEqual(symmetric_gap([(1,5)],[(1,4.9)]),.1)

    def test_mouse_pixel_geography_roundtrip(self):
        camera=Camera(*forward(121.8,31.4),500)
        geod=Geod(ellps="WGS84")
        for x,y in ((0,0),(540,360),(1000,710),(500,340)):
            geographic=inverse(*camera.world(x,y))
            xx,yy=forward(*geographic)
            self.assertAlmostEqual(x,(xx-camera.x)/500+camera.w/2,places=8)
            self.assertAlmostEqual(y,camera.h/2-(yy-camera.y)/500,places=8)
            self.assertLess(geod.inv(*geographic,*inverse(xx,yy))[2],1)

    def test_fragment_source_labels_must_exist(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            (p/"catalog.json").write_text("{}")
            (p/"index.json").write_text(json.dumps({"source_sha256":R1_HASH,
                "catalog":["catalog.json",2,"bad"]}))
            with self.assertRaisesRegex(ValueError,"checksum"):
                audit(p)

    def test_reuse_pan_matches_full_redraw(self):
        class ProbeCanvas:
            def __init__(self):
                self.items={}
                self.seq=0
            def delete(self,name):
                if name=="map":
                    self.items.clear()
                else:
                    del self.items[name]
            def move(self,name,dx,dy):
                for item,xy in self.items.items():
                    self.items[item]=[v for x,y in coords(xy) for v in (x+dx,y+dy)]
            def create_polygon(self,xy,**_):
                self.seq+=1
                self.items[self.seq]=xy
                return self.seq
            def tag_raise(self,*_):
                pass
            def update_idletasks(self):
                pass
        class ProbeStore:
            def visible(self,_):
                return "fine",[("fine","0,0")]
            def get(self,_):
                return {"land":[("a",[0,0,20,0,20,20,0,0],(0,0,20,20)),
                                ("b",[31,0,33,0,33,12,31,0],(31,0,33,12))]}
        canvas=ProbeCanvas()
        renderer=CanvasMap(canvas,ProbeStore(),{"land":"ink"})
        renderer.draw(Camera(12,0,1,24,28))
        moved=renderer.draw(Camera(23,7,1,24,28))
        fast=[canvas.items[i] for i in renderer.active.values()]
        full=renderer.draw(Camera(23,7,1,24,28),reuse=False)
        self.assertEqual(fast,[canvas.items[i] for i in renderer.active.values()])
        self.assertGreater(moved["reused_objects"],0)
        self.assertLess(moved["submitted_vertices"],full["submitted_vertices"])

    def test_study_edge_is_not_a_stroke(self):
        window=box(105,30,108,34)
        p=Polygon([(105,31),(106,31),(106.1,31.4),(106,32),(105,32)])
        g=transform(forward,p)
        display,shore=visual_land(p,g,window,1000,g.simplify(1000,preserve_topology=True))
        study=LineString([forward(105,30),forward(105,34)])
        self.assertTrue(display.is_valid)
        self.assertGreater(display.boundary.intersection(study).length,1000)
        self.assertEqual(shore.intersection(study).length,0)

    def test_real_package_LRU_and_scale(self):
        store=TileStore(self.package,limit=2)
        self.assertEqual(store.level(7500),"overview")
        self.assertEqual(store.level(2500),"medium")
        self.assertEqual(store.level(550),"fine")
        _,keys=store.visible(Camera(*forward(121.8,31.4),550))
        self.assertGreater(len(keys),2)
        for key in keys[:3]:
            store.get(key)
        store.get(keys[2])
        self.assertEqual((store.hit,store.miss,len(store.cache)),(1,3,2))
        self.assertNotIn(keys[0],store.cache)
        _,empty=store.visible(Camera(-80e6,-80e6,500))
        self.assertFalse(empty)

    def test_real_catalog_and_seams(self):
        result=audit(self.package)
        self.report.write_text(json.dumps(result,indent=2),encoding="utf-8")
        self.assertEqual(result["fine"]["land_ids"],9977)
        self.assertGreater(result["overview"]["omitted_land"],0)
        self.assertTrue(all(v["fill_mismatch_over_5mm"]==0 for v in result.values()),result)
        self.assertTrue(all(not v["unpaired_line_endpoints_in_grid"] for v in result.values()),result)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("package",type=Path)
    p.add_argument("report",type=Path)
    a=p.parse_args()
    Fixtures.package=a.package
    Fixtures.report=a.report
    unittest.main(argv=[__file__],verbosity=2)



