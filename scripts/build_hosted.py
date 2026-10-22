"""Build only browser assets, injecting the fictional hosted-demo adapter."""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "public"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from fbn.companion.assets import public_assets


def build():
    if OUTPUT.exists():
        shutil.rmtree(OUTPUT)
    for url, source in public_assets():
        target = OUTPUT / url.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.suffix == ".html":
            text = source.read_text()
            text = text.replace("<head>", '<head><script src="/hosted.js"></script>', 1)
            text = text.replace("local personal evidence and a fictional community preview", "fictional task enrichment and a full conceptual community preview")
            target.write_text(text)
        else:
            shutil.copyfile(source, target)
    print(f"Built {sum(p.is_file() for p in OUTPUT.rglob('*'))} browser assets in public/")


if __name__ == "__main__":
    build()
