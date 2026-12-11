"""Compare the same named rivers and lakes in the legacy map and source archives."""
import argparse
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import shapefile
from shapely.geometry import LineString, Polygon, box, shape
from shapely.ops import transform

from build_basemap import WINDOW, collect, distance, projectors


def named_shapes(source, names):
    with ZipFile(source) as z:
        shp = next(n for n in z.namelist() if n.endswith(".shp"))
        dbf = shp[:-4] + ".dbf"
        with shapefile.Reader(shp=BytesIO(z.read(shp)), dbf=BytesIO(z.read(dbf))) as reader:
            for entry in reader.iterShapeRecords():
                name = entry.record.as_dict()["name"]
                if name in names:
                    yield name, shape(entry.shape.__geo_interface__)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("baseline", type=Path)
    p.add_argument("rivers", type=Path)
    p.add_argument("lakes", type=Path)
    args = p.parse_args()
    data = json.loads(args.baseline.read_text(encoding="utf-8-sig"))
    forward, inverse = projectors()
    result = {}
    for source, names, kind, geometry in (
        (args.rivers, ("Yangtze", "Huang"), "LineString", LineString),
        (args.lakes, ("Poyang Hu", "Dongting Hu"), "Polygon", Polygon),
    ):
        found = list(named_shapes(source, names))
        for name in names:
            a, _ = collect((geometry(v["点"]) for v in data["水系"] if v["名"] == name),
                           box(*WINDOW), kind)
            b, _ = collect((geom for label, geom in found if label == name), box(*WINDOW), kind)
            if kind == "Polygon":
                a, b = a.boundary, b.boundary
            am, bm = (transform(forward, g) for g in (a, b))
            result[name] = {"old_to_source": distance(am, bm, inverse, 1000),
                            "source_to_old": distance(bm, am, inverse, 1000)}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
