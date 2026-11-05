"""Build browser assets for the fictional demo or an explicitly selected snapshot."""
import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "public"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from fbn.app.assets import public_assets


def snapshot_files(source):
    """Validate and select named files; never publish a directory wholesale."""
    source = source.resolve()
    required = ["manifest.json", "index.json", "analytics.json", "dashboard.json"]
    index = json.loads((source / "index.json").read_text())
    if not isinstance(index.get("files"), list) or len(set(index["files"])) != len(index["files"]):
        raise ValueError("Snapshot needs a unique summary selection")
    if set(index["documents"]) != set(index["files"]):
        raise ValueError("Snapshot document inventory does not match selection")
    for name in index["files"]:
        entry = index["documents"][name]
        digest, path = entry["sha256"], entry["path"]
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest) or path != f"summaries/{digest}.json":
            raise ValueError("Invalid snapshot summary path")
        if hashlib.sha256((source / path).read_bytes()).hexdigest() != digest:
            raise ValueError("Snapshot summary content hash does not match")
        required.append(path)
    files = []
    for name in dict.fromkeys(required):
        path = source / name
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(source):
            raise ValueError("Snapshot files must be ordinary files inside export")
        json.loads(path.read_text())
        files.append((name, path))
    return files


def build(snapshot=None, output=None):
    output = Path(output or OUTPUT).resolve()
    if snapshot and (Path(snapshot).resolve().is_relative_to(output) or output.is_relative_to(Path(snapshot).resolve())):
        raise ValueError("Build output cannot contain the snapshot source")
    if ROOT.is_relative_to(output):
        raise ValueError("Build output cannot contain the source repository")
    selected = snapshot_files(Path(snapshot)) if snapshot else []
    if output.exists():
        shutil.rmtree(output)
    for url, source in public_assets():
        target = output / url.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.suffix == ".html":
            text = source.read_text()
            adapter = "snapshot.js" if snapshot else "hosted.js"
            text = text.replace("<head>", f'<head><script src="/{adapter}"></script>', 1)
            if not snapshot:
                text = text.replace("local personal evidence and a fictional community preview", "fictional task enrichment and a full conceptual community preview")
            target.write_text(text)
        else:
            shutil.copyfile(source, target)
    if snapshot:
        shutil.copyfile(ROOT / "web/shared/snapshot.js", output / "snapshot.js")
        (output / "hosted.js").unlink(missing_ok=True)
        for name, source in selected:
            target = output / "snapshot" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    print(f"Built {sum(p.is_file() for p in output.rglob('*'))} allowlisted browser/snapshot files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, help="Explicit exported snapshot directory; default is fictional demo")
    parser.add_argument("--output", type=Path, help="Build output directory (default: ignored public/)")
    args = parser.parse_args()
    build(args.snapshot, args.output)
