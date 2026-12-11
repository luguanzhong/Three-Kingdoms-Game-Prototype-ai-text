"""Executable fixture and artifact checks for the local R1/R2 toolkit."""
import argparse
import json
import tempfile
from pathlib import Path
import unittest
from zipfile import ZipFile

from pyproj import CRS, Geod
import shapely as s
from shapely.geometry import MultiPolygon, Polygon, box, shape

from build_basemap import projectors
from office_inventory import inventory, safe_path
from official_calibration import explicit_conversion, frame_for, verify_crs
from revise_basemap import coast, component_id, contacts, derive, minimum_scale


class GeometryTests(unittest.TestCase):
    def test_source_id_normalizes_ring_direction(self):
        p=box(100,30,101,31)
        self.assertEqual(component_id(p),component_id(s.reverse(p)))

    def test_hole_and_small_island_survive_high_tolerance(self):
        mainland=Polygon([(105,30),(108,30),(108,33),(105,33)],
                         holes=[[(106,31),(106.01,31),(106.01,31.01),(106,31.01)]])
        tiny_island=box(108.1,31,108.101,31.001)
        fixed,_=derive([mainland,tiny_island],(105,29,110,34),5000,projectors()[0])
        self.assertEqual(len(fixed),2)
        self.assertEqual(len(fixed[0].interiors),1)
        self.assertTrue(MultiPolygon(fixed).is_valid)

    def test_frame_pins_and_coast(self):
        frame=box(105,30,108,33)
        p=Polygon([(105,30.1),(106,30.2),(106,30.8),(105,31.1),(105,30.7)])
        output,_=derive([p],frame.bounds,800,projectors()[0])
        self.assertTrue(output[0].boundary.intersection(frame.boundary).equals(
            p.boundary.intersection(frame.boundary)))
        self.assertTrue(coast(output[0],frame.boundary).intersection(frame.boundary).length==0)

    def test_detects_overlap_and_preserves_point_contact(self):
        a,b=box(106,30,106.5,31),box(106.5,31,107,31.5)
        fresh,_=derive([a,b],(105,29,109,33),1400,projectors()[0])
        self.assertEqual(contacts(fresh),{(0,1)})
        with self.assertRaises(ValueError):
            derive([a,box(106.4,30.2,107,31)],(105,29,109,33),100,projectors()[0])

    def test_geodesic_roundtrip_and_lower_bound(self):
        f,i=projectors()
        g=Geod(ellps="WGS84")
        self.assertGreater(minimum_scale(),.97)
        for lon,lat in ((73,18),(136,55),(105,36),(122,31)):
            self.assertLess(g.inv(lon,lat,*i(*f(lon,lat)))[2],1.)
            target=g.fwd(lon,lat,90,1000)[:2]
            projected=((f(*target)[0]-f(lon,lat)[0])**2+(f(*target)[1]-f(lon,lat)[1])**2)**.5
            self.assertGreaterEqual(projected/1000,minimum_scale())


class OfficialTests(unittest.TestCase):
    def test_wrong_crs_rejected_without_relabelling(self):
        self.assertTrue(verify_crs(CRS(4490).to_wkt()).is_geographic)
        with self.assertRaises(ValueError):
            verify_crs(CRS(3857).to_wkt())
        with self.assertRaises(ValueError):
            verify_crs(CRS(4326).to_wkt())

    def test_named_sheets_share_exact_seam(self):
        h50,h51=frame_for("H50"),frame_for("H51")
        self.assertEqual((114.,28.,120.,32.),h50.bounds)
        self.assertEqual(0,h50.intersection(h51).area)
        self.assertEqual(4,h50.intersection(h51).length)
        with self.assertRaises(ValueError):
            frame_for("bad")

    def test_explicit_coordinate_conversion(self):
        lon,lat=explicit_conversion()(121,33)
        self.assertAlmostEqual(lon,121,places=8)
        self.assertNotEqual(lat,33)
        self.assertLess(Geod(ellps="WGS84").inv(121,33,lon,lat)[2],.01)

    def test_corrupt_crc_detected(self):
        with tempfile.TemporaryDirectory() as path:
            parent=Path(path)
            source=parent/"raw"; source.mkdir()
            archive=source/"bad.zip"
            with ZipFile(archive,"w") as z:
                z.writestr("J51.gdb.zip",b"UNIQUE_PAYLOAD")
            archive.write_bytes(archive.read_bytes().replace(b"UNIQUE_PAYLOAD",b"INVALID_CONTENT"[:14]))
            with self.assertRaises((ValueError, __import__("zipfile").BadZipFile)):
                inventory(source,parent/"extract")

    def test_reject_zip_traversal(self):
        for name in ("../escape","/absolute","C:/escape","x\\y"):
            with self.assertRaises(ValueError):
                safe_path(name)


class ArtifactTests(unittest.TestCase):
    def test_r1_artifact(self):
        root=self.candidate_dir
        artifact=json.loads((root/"candidate-r1.json").read_text(encoding="utf-8"))
        metrics=json.loads((root/"topology-r1.json").read_text(encoding="utf-8"))
        self.assertEqual(artifact["land_semantics"]["outside_frame"],"unknown")
        self.assertEqual(artifact["land_semantics"]["authoritative_level"],"fine")
        self.assertEqual(len(set(artifact["component_ids"])),len(artifact["component_ids"]))
        for level,data in artifact["levels"].items():
            land=shape(data["land"])
            self.assertTrue(land.is_valid)
            self.assertEqual(len(land.geoms),len(artifact["component_ids"]))
            if level=="fine":
                self.assertEqual([component_id(p) for p in land.geoms],artifact["component_ids"])
            self.assertEqual(sum(len(p.interiors) for p in land.geoms),metrics["fine_holes"])
            self.assertTrue(coast(land,box(*artifact["bounds"]).boundary).equals_exact(
                s.normalize(shape(data["coast"])),0))
        self.assertLessEqual(metrics["levels"]["medium"]["coast_error"]["ground_upper_m"],500)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-dir",required=True,type=Path)
    ArtifactTests.candidate_dir=parser.parse_args().candidate_dir
    unittest.main(argv=[__file__],verbosity=2)


