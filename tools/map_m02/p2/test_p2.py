"""P2 engineering tests using synthetic fixtures, actual output, and frozen predecessors."""
import argparse
import json
from pathlib import Path
import unittest

import numpy as np
from PIL import Image
import pyogrio
import rasterio as rio
from rasterio.windows import Window
from shapely.geometry import Polygon, box

from p2_fetch import ZONES
from p2_raster import CRS, NODATA, PRODUCTS, derive, sha
from p2_stats import stats


def get(p):
    return json.loads(p.read_bytes())


class P2(unittest.TestCase):
    def test_plane(self):
        z=np.indices((70,70),dtype=np.float32)[1]*30
        r=derive(z)
        self.assertAlmostEqual(r["slope"][35,35],45,places=5)
        self.assertAlmostEqual(r["aspect"][35,35],270,places=5)
        self.assertAlmostEqual(r["relief"][35,35],960,places=3)

    def test_flat_and_structural_boundaries(self):
        r=derive(np.full((70,70),22,dtype="float32"))
        self.assertEqual(r["aspect"][35,35],NODATA)
        self.assertEqual(r["slope"][35,35],0)
        self.assertEqual(r["landforms"][35,35],4)
        self.assertEqual(r["cost"][35,35],1)
        self.assertEqual(r["relief"][15,35],NODATA)
        self.assertEqual(r["slope"][0,35],NODATA)

    def test_void_halo(self):
        z=np.full((70,70),20,dtype="float32")
        z[35,35]=NODATA
        r=derive(z)
        self.assertEqual(r["slope"][35,34],NODATA)
        self.assertEqual(r["slope"][35,33],0)
        self.assertEqual(r["relief"][35,19],NODATA)
        self.assertEqual(r["relief"][35,18],0)
        self.assertEqual(r["landforms"][35,35],255)

    def test_raw_and_protected_hashes(self):
        recovery=get(self.work/"recovery/manifest.json")
        self.assertTrue(recovery["status_and_hash_roundtrip"])
        self.assertEqual(recovery["head"],recovery["cloned_head"])
        for name,h in recovery["prior_output_sha256"].items():
            self.assertEqual(sha(self.ws/name),h,name)
        for name,h in recovery["original_official_sha256"].items():
            self.assertEqual(sha(self.project/name),h,name)
        for a in get(self.work/"raw/acquisition.json"):
            if "sha256" in a:
                self.assertEqual(sha(self.work/"raw"/a["file"]),a["sha256"])

    def test_native_mosaic_grid_and_samples(self):
        for zone in "AB":
            a=get(self.out/zone/"raster-audit.json")
            self.assertEqual(len(a["tiles"]),6)
            self.assertEqual(len(a["native_seams"]),7)
            self.assertGreater(a["source_exact_spotchecks"],160)
            self.assertEqual(a["source_native_max_delta_m"],0)
            native=rio.open(self.out/zone/"native_dsm.tif")
            dem=rio.open(self.out/zone/"dem_30m.tif")
            with native,dem:
                self.assertEqual(native.crs.to_epsg(),4326)
                self.assertEqual(dem.crs.to_epsg(),CRS[zone])
                self.assertEqual(dem.res,(30,30))
                self.assertEqual(dem.nodata,NODATA)
                self.assertIn("3855",dem.tags()["vertical_crs"])
                self.assertEqual(a["dem_counts"]["interior_nodata"],0)
                self.assertEqual(dem.overviews(1),[2,4,8,16])

    def test_derived_block_seam(self):
        for zone in "AB":
            path=self.out/zone
            with rio.open(path/"dem_30m.tif") as ds:
                x=((ds.width//2)//512)*512
                y=((ds.height//2)//512)*512
                tile=ds.read(1,window=Window(x-22,y-22,44,44))
                r=derive(tile)
                for name in PRODUCTS:
                    with rio.open(path/(name+".tif")) as dst:
                        self.assertEqual(ds.transform,dst.transform)
                        self.assertEqual(ds.shape,dst.shape)
                        self.assertEqual(ds.crs,dst.crs)
                        got=dst.read(1,window=Window(x-3,y-3,6,6))
                        np.testing.assert_allclose(got,r[name][19:25,19:25],rtol=0,atol=.005)

    def test_geometry_validation_and_outside(self):
        invalid=Polygon([(0,0),(1,1),(0,1),(1,0),(0,0)])
        with self.assertRaises(ValueError):
            stats(self.out,"A",invalid)
        outside=stats(self.out,"A",box(101,30,102,31))
        self.assertEqual(outside["covered_fraction"],0)

    def test_polygon_with_hole(self):
        outer=box(112.8,29.18,112.85,29.24)
        hole=box(112.818,29.20,112.83,29.215)
        full=stats(self.out,"A",outer)
        ring=stats(self.out,"A",outer.difference(hole))
        self.assertLess(ring["input_area_km2"],full["input_area_km2"])
        self.assertLess(ring["dem_30m"]["n"],full["dem_30m"]["n"])
        self.assertGreaterEqual(ring["water_fraction_of_covered_area"],0)
        self.assertLessEqual(ring["water_fraction_of_covered_area"],1)

    def test_vector_rows_and_flag_sheets(self):
        validation=get(self.out/"water-validation.json")
        for zone in "AB":
            sources=self.out/zone/"workbench.gpkg"
            for name,n in validation[zone]["gpkg"].items():
                crs=pyogrio.read_info(sources,layer=name)
                self.assertEqual(crs["features"],n)
                self.assertEqual(crs["crs"],"EPSG:4326")
            self.assertGreater(validation[zone]["samples"]["valid_river_samples"],10000)
            self.assertLessEqual(validation[zone]["prioritized_review_locations"],9)
            with Image.open(self.out/"preview"/(zone+"-review.png")) as png:
                self.assertGreater(png.width,800)

    def test_project_layer_sources(self):
        audit=get(self.out/"qgis-reopen.json")
        self.assertTrue(audit["xml_and_gdal_reopen"])
        self.assertEqual(len(audit["layers"]),26)
        self.assertFalse(audit["qgis_application_run"])

    def test_tile_pyramid_and_offline_browser(self):
        for zone in "AB":
            p=self.out/"preview"
            d=get(self.out/zone/"pyramid-audit.json")
            for name,n in d["tile_counts"].items():
                files=list((p/"tiles"/zone/name).glob("*.png"))
                self.assertEqual(len(files),n)
                with Image.open(files[0]) as im:
                    self.assertEqual(im.size,(256,256))
            self.assertTrue((p/(zone+"-terrain.png")).exists())
        self.assertEqual(get(self.out/"browser-validation.json")["status"],"PASS")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("out","work","ws","project"):
        p.add_argument(name,type=Path)
    a=p.parse_args()
    for n,v in vars(a).items():
        setattr(P2,n,v)
    unittest.main(argv=[__file__],verbosity=2)
