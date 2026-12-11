"""Propose named routes on the FAO graph and keep H49 geometries in a reference group."""
from collections import defaultdict

import pyogrio
import shapely as s
from shapely.geometry import box
from shapely.ops import transform

from build_basemap import collect, projectors
from h49_water import TARGETS, official_match, area_km2
from official_calibration import explicit_conversion
from network import GEO_WINDOW, STUDY

FORWARD, INVERSE=projectors()
RIVERS=("湘江","资水","沅江（沅水）","澧水","长江（下荆江一带）")
RIVER_IDS=dict(zip(RIVERS,("river-xiang","river-zi","river-yuan","river-li","river-yangtze")))
LAKES={
    "洞庭湖":"FG03841L","目平湖":"FG01536L","七里湖":"FG99999L",
    "东南湖":"FG01816L","万子湖":"FG02026L","横岭湖":"FG01176L",
    "大通湖":"FG03764L","洪湖":"FB01623L"
}
SYSTEM_REFS=("洞庭湖","目平湖","七里湖","东南湖","万子湖","横岭湖")
H49_FOOTPRINT=box(108,28,114,32)

GRAPH_MATCH_M=3500
MIN_COVERAGE=.40
MIN_DISCHARGE=8
MAX_BRACKET_GAP_M=16500


def local_layer(path, layer, columns):
    convert=explicit_conversion()
    info,fids,raw,values=pyogrio.raw.read(path,layer=layer,bbox=STUDY,columns=columns,return_fids=True)
    for fid,wkb,row in zip(fids,raw,zip(*values)):
        if not wkb:
            continue
        g=s.from_wkb(wkb)
        g=transform(convert,g if g.is_valid else s.make_valid(g))
        if g.intersects(GEO_WINDOW):
            yield int(fid),dict(zip(info["fields"],row)),g


def official_groups(gdb):
    river_rows=list(local_layer(gdb,"HYDL",["GB","HYDC","NAME"]))
    area_rows=list(local_layer(gdb,"HYDA",["GB","HYDC","NAME"]))
    rivers={name:collect((g for _,a,g in river_rows if official_match(a,name,"river",TARGETS[name][1])),
                         GEO_WINDOW,"LineString")[0] for name in RIVERS}
    lakes={name:collect((g for _,a,g in area_rows if a.get("NAME")==name
                        and a.get("HYDC")==code and int(a["GB"])==230101),
                        GEO_WINDOW,"Polygon")[0] for name,code in LAKES.items()}
    if any(g.is_empty for g in (*rivers.values(),*lakes.values())):
        raise ValueError("Incomplete official identity reference group")
    return rivers,lakes


def route_corridor(rows, references):
    prepared={k:transform(FORWARD,g.intersection(GEO_WINDOW)) for k,(g,a) in rows.items()
              if a["dis_av_cms"]>=MIN_DISCHARGE and g.intersects(GEO_WINDOW)}
    ids=list(prepared)
    geoms=list(prepared.values())
    index=s.STRtree(geoms)
    selections={}
    for name, reference in references.items():
        corridor=transform(FORWARD,reference).buffer(GRAPH_MATCH_M)
        support={}
        for i in index.query(corridor,predicate="intersects"):
            g=geoms[i]
            covered=g.intersection(corridor).length
            if g.length and covered/g.length>=MIN_COVERAGE:
                support[ids[i]]=covered

        best=(0,0,[])
        for start in sorted(support):
            score=0
            gap=0
            path=[]
            kept=0
            seen=set()
            edge=start
            while edge in prepared and edge not in seen:
                seen.add(edge)
                path.append(edge)
                if edge in support:
                    score+=support[edge]
                    gap=0
                    kept=len(path)
                else:
                    gap+=prepared[edge].length
                    if gap>MAX_BRACKET_GAP_M:
                        break
                edge=rows[edge][1]["next_down"]
            if (score,kept)>best[:2]:
                best=(score,kept,path[:kept])
        if not best[2]:
            selections[name]={"source_ids":[],"supported_records":len(support)}
            continue
        chosen=best[2]
        selections[name]={"source_ids":chosen,"supported_records":len(support),
                          "selected_directly_supported":sum(i in support for i in chosen),
                          "bracketed_source_ids":[i for i in chosen if i not in support],
                          "alternate_supported_ids":sorted(set(support)-set(chosen)),
                          "matched_support_lcc_km":best[0]/1000,
                          "confidence":"provisional reference identity, source geometry unchanged"}
    return selections


def classify_surfaces(surface_records, lake_refs, routes):
    """Only complete source components are associated. Do not cut water at reference shores."""
    lake_matches={}
    by_kind=defaultdict(list)
    grouped=defaultdict(list)
    for row in surface_records:
        g=row["geometry"]
        scores={n:area_km2(g.intersection(h)) for n,h in lake_refs.items()
                if g.intersects(h)}
        scores={key:value for key,value in scores.items() if value>=.03}
        ranked=sorted(scores.items(),key=lambda v:-v[1])
        system_hits=[n for n,a in ranked if n in SYSTEM_REFS and a>.8]
        entity=None
        if len(system_hits)>=3 and g.area>.01:
            kind="connected_lake_system_water"
            entity="lake-system-dongting"
            grouped[entity].append(row["surface_id"])
        elif ranked and ranked[0][0] in ("大通湖","洪湖") and ranked[0][1]>=.75*row["area_km2"] and row["area_km2"]>=20:
            entity={"大通湖":"lake-datong","洪湖":"lake-honghu"}[ranked[0][0]]
            kind="independent_lake_candidate"
            grouped[entity].append(row["surface_id"])
        else:
            crossing={name: h.intersection(g).length for name,h in routes.items()
                      if not h.is_empty and g.intersects(h)}
            crossing={n:v for n,v in crossing.items() if v>.012}
            kind="river_surface_candidate" if crossing and not system_hits else "unclassified_permanent_water"
        by_kind[kind].append(row)
        row.update(semantic_kind=kind,entity_id=entity)
        if scores or entity:
            lake_matches[row["surface_id"]]={"assigned_entity":entity,"semantic_kind":kind,
                                              "official_overlay_km2":scores}
    return dict(by_kind),dict(grouped),lake_matches
