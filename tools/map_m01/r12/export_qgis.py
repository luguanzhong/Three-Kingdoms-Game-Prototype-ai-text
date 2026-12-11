"""Export an independently readable GeoPackage for a Bohai map editing pilot."""
import argparse
from pathlib import Path
import json
import sqlite3

import numpy as np
import pyogrio
import shapely as s
from shapely.geometry import LineString, Point, box, shape

from build_basemap import parts

PILOT=(117,36,125,41.5)
FIELDS=("object_id","source","version","license_note","category","edit_state")


def put(path, layer, kind, records, descriptions):
    items=[(identifier,g) for identifier,geometry in records for g in parts(geometry,kind)]
    arrays=[np.asarray([identifier for identifier,_ in items],dtype=object)]
    arrays.extend(np.asarray([value]*len(items),dtype=object) for value in descriptions)
    pyogrio.raw.write(path,geometry=np.asarray([s.to_wkb(g) for _,g in items],dtype=object),
                     field_data=arrays,fields=FIELDS,layer=layer,driver="GPKG",geometry_type=kind,
                     crs="EPSG:4326",layer_options={"SPATIAL_INDEX":"YES"})


def export(args):
    if args.output.exists():
        raise FileExistsError(args.output)
    data=json.loads(args.candidate.read_text(encoding="utf-8"))
    initial=json.loads(args.initial.read_text(encoding="utf-8"))
    old=json.loads(args.old.read_text(encoding="utf-8"))
    extent=box(*PILOT)
    source=("GSHHG","2.3.7","LGPL; local review","land","reference")
    fine=list(parts(shape(data["levels"]["fine"]["land"]),"Polygon"))
    areas=list(zip(data["component_ids"],fine))
    clipped=[(i,g.intersection(extent)) for i,g in areas if g.intersects(extent)]
    put(args.output,"land_fine","Polygon",clipped,source)
    islands=[(i,g) for i,g in areas if extent.covers(g) and g.area<5]
    put(args.output,"islands_fine","Polygon",islands,(*source[:3],"island","reference"))
    coast=(("coast_A",s.union_all([LineString(l) for l in old["底图"]["海岸线"]]),("Natural Earth derived","legacy","public domain")),
           ("coast_B",shape(initial["levels"]["medium"]["coast"]),source[:3]),
           ("coast_C",shape(data["levels"]["medium"]["coast"]),source[:3]),
           ("coast_fine",shape(data["levels"]["fine"]["coast"]),source[:3]))
    for layer,g,provenance in coast:
        put(args.output,layer,"LineString",[(layer,g.intersection(extent))],(*provenance,"coast","reference"))
    for layer,kind in (("rivers","LineString"),("lakes","Polygon")):
        g=shape(data["levels"]["fine"][layer])
        put(args.output,layer,kind,[(f"{layer}-{i}",p.intersection(extent))
            for i,p in enumerate(parts(g,kind)) if p.intersects(extent)],
            ("Natural Earth","5.0.0","public domain",layer,"reference"))
    put(args.output,"pilot_window","Polygon",[("bohai",extent)],("M0.1","R1","local pilot","study_area","reference"))
    for layer,kind in (("historical_places","Point"),("historical_edit_areas","Polygon"),("dem_catalog","Polygon")):
        put(args.output,layer,kind,[],("project","R1","unset",layer,"user_edit"))
    verify(args.output)
    if args.restricted:
        if not args.reference or not args.calibration:
            raise ValueError("Official reference and calibration are required for the local-only GeoPackage")
        if args.restricted.exists():
            raise FileExistsError(args.restricted)
        ref=json.loads(args.reference.read_text(encoding="utf-8"))
        stats=json.loads(args.calibration.read_text(encoding="utf-8"))
        for key,kind in (("coast","LineString"),("marine_area","Polygon"),("river_surface","Polygon"),
                         ("island_name_point","Point"),("maritime_boundary_point","Point")):
            records=[(f"{v['tile']}-{i}",shape(v["geometry"]).intersection(extent))
                     for i,v in enumerate(ref.get(key,[]))]
            put(args.restricted,"official_"+key,kind,records,
                ("NGCC","2021 / 2019 vintage","local research only",key,"reference"))
        marks=[]
        for region,values in stats["coast"].items():
            v=values["variants"]["C_R1_medium"]["official_to_map"]
            if v and extent.covers(Point(v["max_lonlat"])):
                marks.append((region,Point(v["max_lonlat"])))
        put(args.restricted,"maximum_difference","Point",marks,
            ("NGCC + R1","calibration","local research only","outlier","inspection"))
        controls=[]
        for name,v in stats["transects"].items():
            if extent.intersects(LineString(v["ends"])):
                controls.append((name,LineString(v["ends"]).intersection(extent)))
        put(args.restricted,"transect_controls","LineString",controls,
            ("calibration","R2","local research only","control_section","inspection"))
        verify(args.restricted)


def verify(path):
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
        assert db.execute("PRAGMA application_id").fetchone()[0]==0x47504B47
    for layer,typ in pyogrio.list_layers(path):
        info=pyogrio.read_info(path,layer=layer)
        assert info["crs"]=="EPSG:4326",info
        print(path.name,layer,typ,info["features"])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("candidate","initial","old","output"):
        p.add_argument("--"+name,type=Path,required=True)
    for name in ("reference","restricted","calibration"):
        p.add_argument("--"+name,type=Path)
    export(p.parse_args())
