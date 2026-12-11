"""Acquire only the twelve documented P2 Copernicus tiles and a local FAO query."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest
import json
from pathlib import Path
import subprocess
from urllib.parse import urlencode

ZONES = {"A": (111.78, 28.63, 113.49, 29.98), "B": (106.76, 32.85, 107.97, 34.08)}
FAO = "https://data.apps.fao.org/map/gsrv/gsrv1/aquamaps/wfs"


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def download(item):
    root, zone, name, url, limit = item
    dest = root / name
    pending = dest.with_suffix(dest.suffix + ".part")
    if not dest.exists():
        p = subprocess.run(["curl.exe", "-fLsS", "--retry", "2", "--connect-timeout", "14",
                            "--max-time", "95", "--max-filesize", str(limit), "-o", str(pending), url],
                           capture_output=True, text=True)
        if p.returncode:
            print(name, p.stderr.strip(), flush=True)
            return {"zone": zone, "file": name, "url": url, "error": p.stderr.strip()}
        pending.replace(dest)
    print(zone, name, dest.stat().st_size, flush=True)
    return {"zone": zone, "file": name, "url": url, "bytes": dest.stat().st_size, "sha256": digest(dest)}


def main(root):
    root.mkdir(parents=True, exist_ok=True)
    jobs = []
    for zone, (w, s, e, n) in ZONES.items():
        for lat in range(int(s), int(n) + 1):
            for lon in range(int(w), int(e) + 1):
                tag = f"Copernicus_DSM_COG_10_N{lat:02d}_00_E{lon:03d}_00_DEM"
                name = tag + ".tif"
                jobs.append((root, zone, name, f"https://copernicus-dem-30m.s3.amazonaws.com/{tag}/{name}", 90_000_000))
    query = dict(service="WFS", version="2.0.0", request="GetFeature",
                 typeNames="aquamaps:river_network", srsName="EPSG:4326",
                 bbox="106.73,32.82,108.00,34.11,urn:ogc:def:crs:OGC::CRS84")
    jobs.extend([
        (root, "B-River", "fao-b-count.xml", FAO + "?" + urlencode({**query, "resultType":"hits"}), 500_000),
        (root, "B-River", "fao-b.geojson", FAO + "?" + urlencode({**query, "outputFormat":"application/json","count":10000}), 15_000_000),
        (root, "license", "copernicus-aws-readme.html", "https://copernicus-dem-30m.s3.amazonaws.com/readme.html", 2_000_000),
    ])
    with ThreadPoolExecutor(max_workers=5) as pool:
        records = list(pool.map(download, jobs))
    (root / "acquisition.json").write_text(json.dumps(records, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    if any("error" in row for row in records if row["zone"] in ZONES):
        raise SystemExit("One or more DEM tiles are missing. Originals already received were retained.")


if __name__ == "__main__":
    import sys
    main(Path(sys.argv[1]))
