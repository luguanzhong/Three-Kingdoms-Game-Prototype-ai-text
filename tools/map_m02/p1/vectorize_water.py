"""Vectorize the published ESA permanent-water class within the P1 surface window."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import rasterio
from rasterio.features import shapes
from rasterio.merge import merge
import shapely as s
from shapely.geometry import box, mapping, shape

from build_basemap import parts
from h49_water import area_km2

SURFACE=(111.72,28.55,113.64,30.08)
WATER_CLASS=80
MIN_AREA_KM2=.08
ESA_SHA={
    "ESA_N27E111.tif":"d3880dbd10c409046e966f04664801b69b0de33a1366c65a6ccc5ef026a73bd5",
    "ESA_N30E111.tif":"00454dd4b7cc0705ff9d876b9d37b9001c2bf5a17834692c462450b358abe60e",
}


def water_components(tiles):
    pixels, affine = merge(tiles,bounds=SURFACE,indexes=[1],nodata=0,dtype="uint8",
                           target_aligned_pixels=False)
    band=pixels[0]
    valid=(band!=0)
    if (~valid).any():
        raise ValueError("A source tile is missing from the full surface window")
    mask=(band==WATER_CLASS)
    counts=Counter({"raster_cells":int(band.size),"water_cells":int(mask.sum())})
    # Vectorizing only the water class avoids allocating geometries for land patches.
    records=[]
    window=box(*SURFACE)
    for raw, code in shapes(band,mask=mask,connectivity=4,transform=affine):
        if code!=WATER_CLASS:
            raise ValueError("Unexpected land cell selected as water")
        g=shape(raw)
        counts["raw_water_components"]+=1
        if g.area < MIN_AREA_KM2/12500:
            continue
        if not g.is_valid:
            counts["validity_repairs"]+=1
            g=s.make_valid(g)
        polygons=list(parts(g.intersection(window),"Polygon"))
        if not polygons:
            continue
        g=s.normalize(s.union_all(polygons))
        area=area_km2(g)
        if area<MIN_AREA_KM2:
            continue
        if not g.is_valid:
            raise ValueError("Polygonization left invalid water geometry")
        part_id="esa2021-80-"+sha256(s.to_wkb(g,byte_order=1)).hexdigest()[:20]
        records.append({"type":"Feature","id":part_id,"geometry":mapping(g),
                        "properties":{"surface_id":part_id,"area_km2":area,"class_code":80,
                                      "touches_study_edge":g.distance(window.boundary)<1e-10,
                                      "vertices":int(s.get_num_coordinates(g)),
                                      "holes":sum(len(p.interiors) for p in parts(g,"Polygon"))}})
    counts["retained_components"]=len(records)
    counts["dropped_small_components"]=counts["raw_water_components"]-len(records)
    records.sort(key=lambda f:f["id"])
    return records,dict(counts),(band.shape,tuple(affine))


def main(raw,out):
    from h49_water import sha
    tiles=[]
    metadata=[]
    for name,digest in ESA_SHA.items():
        path=raw/name
        if sha(path)!=digest:
            raise ValueError(f"Unexpected original checksum for {name}")
        data=rasterio.open(path)
        if data.crs.to_epsg()!=4326 or data.count!=1 or data.dtypes!=("uint8",):
            raise ValueError(f"Unexpected raster schema: {name}")
        metadata.append({"file":name,"sha256":digest,"bytes":path.stat().st_size,
                         "crs":str(data.crs),"pixel_deg":data.res,
                         "bbox":tuple(data.bounds),"shape":data.shape})
        tiles.append(data)
    try:
        features, counts, grid=water_components(tiles)
    finally:
        for data in tiles:
            data.close()
    out.mkdir(parents=True,exist_ok=True)
    product={"type":"FeatureCollection","features":features}
    (out/"esa-water.geojson").write_text(json.dumps(product,separators=(",",":")),
                                       encoding="utf-8")
    (out/"esa-water-receipt.json").write_text(json.dumps({
        "bounds":SURFACE,"release":"2021 v200","class":WATER_CLASS,"min_km2":MIN_AREA_KM2,
        "source_tiles":metadata,"counts":counts,"grid":grid,
        "retained_total_area_km2":sum(f["properties"]["area_km2"] for f in features)
    },indent=2)+"\n",encoding="utf-8")
    print("ESA 2021 water:",counts, flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    main(args.raw,args.out)
