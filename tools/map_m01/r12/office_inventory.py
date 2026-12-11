from pathlib import Path, PurePosixPath
from zipfile import ZipFile
from hashlib import file_digest
from io import BytesIO
import json
import shutil
import sys

def sha(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()

def safe_path(name):
    p = PurePosixPath(name)
    if p.is_absolute() or '..' in p.parts or any(':' in s or '\\' in s for s in p.parts):
        raise ValueError(f'Unsafe archive path {name}')
    return Path(*p.parts)

def inventory(source, target):
    target.mkdir(parents=True, exist_ok=True)
    archives = []
    for f in sorted(source.rglob('*.zip')):
        row = dict(name=f.name, size=f.stat().st_size, sha256=sha(f), tiles=[])
        with ZipFile(f) as outer:
            if (failure := outer.testzip()) is not None:
                raise ValueError(f'CRC failure {f.name}: {failure}')
            row['crc_ok'] = True
            for name in sorted(outer.namelist()):
                if not name.lower().endswith('.zip'):
                    continue
                content = outer.read(name)
                with ZipFile(BytesIO(content)) as tile:
                    if (failure := tile.testzip()) is not None:
                        raise ValueError(f'CRC failure {name}: {failure}')
                    sub = dict(name=name, size=len(content),
                               sha256=__import__('hashlib').sha256(content).hexdigest(),
                               crc_ok=True, members=tile.namelist())
                    row['tiles'].append(sub)
                    tile_folder = target / Path(name).stem
                    for item in tile.infolist():
                        dest = tile_folder / safe_path(item.filename)
                        if item.is_dir():
                            dest.mkdir(parents=True, exist_ok=True)
                        else:
                            dest.parent.mkdir(parents=True, exist_ok=True)
                            with tile.open(item) as stream, dest.open('wb') as out:
                                shutil.copyfileobj(stream, out)
        archives.append(row)
    return archives

if __name__ == '__main__':
    source, target, report = map(Path, sys.argv[1:])
    report.write_text(json.dumps(inventory(source, target), ensure_ascii=False, indent=2), encoding='utf-8')
