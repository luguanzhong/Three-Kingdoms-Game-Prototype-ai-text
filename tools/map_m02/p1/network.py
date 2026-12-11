"""Build a source-directed regional graph. Source geometry is only clipped."""
from collections import Counter, defaultdict, deque
from hashlib import sha256
import json
from pathlib import Path

from shapely import line_merge, normalize, to_wkb
from shapely.geometry import LineString, Point, box, shape

from build_basemap import parts
from h49_water import GEOD, length_km, sha

STUDY=(110.75,27.65,114.05,30.65)
COMPARE=(111.3,28.4,113.75,30.45)
GEO_WINDOW=box(*STUDY)
SOURCE="fao-aquastat-rivers-2026"
ATTRS=("hyriv_id","next_down","main_riv","ord_flow","dis_av_cms","upland_skm",
       "dist_dn_km","dist_up_km","hybas_l12","endorheic","fid","smooth_100","dis_m3_pmn")


def load_rivers(raw):
    src=raw/"fao-rivers.geojson"
    collection=json.loads(src.read_bytes())
    published=json.loads((raw/"fao-rivers-receipt.json").read_bytes())
    source_sha=sha(src)
    if source_sha!=published["sha256"] or collection["crs"]["properties"]["name"]!="urn:ogc:def:crs:EPSG::4326":
        raise ValueError("FAO acquisition manifest or CRS mismatch")
    rows={}
    got=set()
    for feature in collection["features"]:
        geom=shape(feature["geometry"])
        if geom.geom_type=="MultiLineString":
            geom=line_merge(geom,directed=True)
        fields={k:feature["properties"][k] for k in ATTRS}
        ident=fields["hyriv_id"]
        got.add(fields["fid"])
        if ident in rows or geom.geom_type!="LineString" or not geom.is_valid or not geom.is_simple:
            raise ValueError(f"Invalid, duplicate or non-simple source HYRIV_ID {ident}")
        if not all(110 < x < 115 and 27 < y < 32 for x,y in geom.coords):
            raise ValueError("Unexpected regional source CRS or coverage")
        rows[ident]=(geom,fields)
    if len(collection["features"])!=published["count_server"] or len(got)!=published["count_server"]:
        raise ValueError("Server feature IDs and data do not match")
    source_links=0
    unmatched_links=[]
    for k,(g,a) in rows.items():
        h=rows.get(a["next_down"])
        if h is None:
            continue
        source_links+=1
        distance=GEOD.inv(*g.coords[-1],*h[0].coords[0])[2]
        if distance>.01:
            unmatched_links.append((k,a["next_down"],distance))
    receipt={"file":src.name,"bytes":src.stat().st_size,"sha256":source_sha,
             "source_records":len(rows),"endpoint_matches":source_links-len(unmatched_links),
             "source_gap_count":len(unmatched_links),"source_gap_examples":unmatched_links[:20],
             "published_catalogue":"e22667af-3977-4e9f-b58b-67fb91b0fa87",
             "wfs_count_receipt_sha256":sha(raw/"fao-rivers-hits.xml")}
    return rows,receipt


def walk(rows,start):
    ids=[]
    seen=set()
    k=start
    while k in rows and k not in seen:
        ids.append(k)
        seen.add(k)
        k=rows[k][1]["next_down"]
    return ids,k


def ordered_fragments(g,window):
    frag=[]
    for clipped in parts(g.intersection(window),"LineString"):
        start,end=(g.project(Point(x)) for x in (clipped.coords[0],clipped.coords[-1]))
        if start>end:
            clipped=LineString(clipped.coords[::-1])
        frag.append((min(start,end), clipped))
    return [p for _,p in sorted(frag,key=lambda row:row[0])]


def point_id(xy):
    key=f"{xy[0]:.9f}/{xy[1]:.9f}"
    return "node-"+sha256(key.encode()).hexdigest()[:20]


def build_graph(rows,window=GEO_WINDOW):
    nodes={}
    graph={}
    issues=[]
    by_hydro=defaultdict(list)
    for k,(g,a) in sorted(rows.items()):
        for i,part in enumerate(ordered_fragments(g,window),1):
            if not part.length:
                continue
            ident=f"hr10-{k}-{i}"
            a_id,b_id=(point_id(xy) for xy in (part.coords[0],part.coords[-1]))
            for key,xy in ((a_id,part.coords[0]),(b_id,part.coords[-1])):
                p=Point(xy)
                if key not in nodes:
                    nodes[key]={"node_id":key,"geometry":p,"in_degree":0,"out_degree":0,
                                "window_cut":int(p.distance(window.boundary)<1e-8)}
            nodes[a_id]["out_degree"]+=1
            nodes[b_id]["in_degree"]+=1
            edge={"reach_id":ident,"source_id":k,"source_fid":a["fid"],
                  "next_down_id":a["next_down"],"main_riv_id":a["main_riv"],
                  "from_id":a_id,"to_id":b_id,"geometry":part,"length_km":length_km(part),
                  "flow_order":a["ord_flow"],"mean_discharge":a["dis_av_cms"],
                  "upstream_km2":a["upland_skm"],"hybas_l12":a["hybas_l12"],
                  "flow_model_cls":a["smooth_100"],"min_month_discharge":a["dis_m3_pmn"],
                  "direction":"source NEXT_DOWN, modelled",
                  "partial_clip":int(not part.equals(g))}
            graph[ident]=edge
            by_hydro[k].append(ident)

    links={}
    for k,idents in by_hydro.items():
        upstream=graph[idents[-1]]
        next_k=upstream["next_down_id"]
        next_edges=by_hydro.get(next_k,())
        if next_edges and upstream["to_id"]==graph[next_edges[0]]["from_id"]:
            links[upstream["reach_id"]]=next_edges[0]
        elif not nodes[upstream["to_id"]]["window_cut"]:
            issues.append({"reason":"source_outlet" if not next_k else "downstream_location_unconfirmed",
                           "object_id":upstream["reach_id"],"next_down_id":next_k,
                           "geometry":nodes[upstream["to_id"]]["geometry"]})
    seen={}
    duplicates=[]
    for ident,edge in graph.items():
        geom=to_wkb(normalize(edge["geometry"]),byte_order=1)
        if geom in seen:
            duplicates.append([seen[geom],ident])
        else:
            seen[geom]=ident
    indegrees=Counter(e["to_id"] for e in graph.values())
    outgoing=defaultdict(list)
    for e in graph.values():
        outgoing[e["from_id"]].append(e["to_id"])
    queue=deque(n for n in nodes if indegrees[n]==0)
    removed=0
    while queue:
        n=queue.popleft()
        removed+=1
        for m in outgoing[n]:
            indegrees[m]-=1
            if not indegrees[m]:
                queue.append(m)

    for n in nodes.values():
        n["node_class"]=("window_cut" if n["window_cut"] else
                         "confluence" if n["in_degree"]>1 else
                         "split" if n["out_degree"]>1 else
                         "source_endpoint" if n["in_degree"]==0 else
                         "outlet" if n["out_degree"]==0 else "continuity")
    report={"directed_reaches":len(graph),"network_nodes":len(nodes),"native_visible_links":len(links),
            "source_reaches_clipped_in_window":len(by_hydro),
            "total_ground_km":sum(r["length_km"] for r in graph.values()),
            "model_unresolved_outlets":len(issues),"exact_duplicate_reaches":duplicates,
            "cycle_or_downstream_of_cycle_nodes":len(nodes)-removed,
            "node_class_counts":dict(Counter(n["node_class"] for n in nodes.values()))}
    return graph,nodes,by_hydro,links,issues,report
