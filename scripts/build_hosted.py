"""Build only browser assets, injecting the fictional hosted-demo adapter."""
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "public"


def build():
    if OUTPUT.exists():
        shutil.rmtree(OUTPUT)
    for source in (ROOT / "app").rglob("*"):
        if not source.is_file() or source.suffix not in {".html", ".css", ".js", ".svg"}:
            continue
        target = OUTPUT / source.relative_to(ROOT / "app")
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
