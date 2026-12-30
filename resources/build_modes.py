"""Add the first two button symbols to a local copy of the prepared family."""
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import sys

root = Path(__file__).resolve().parent
assets = root.parent / "docs/ui-v2"
sys.path.insert(0, str(assets))
import build_icons

with TemporaryDirectory() as tmp:
    build_icons.ROOT = Path(tmp)
    for path in [assets/"command.svg", assets/"centers.svg", root/"project.svg", root/"intersect.svg"]:
        shutil.copy(path, tmp)
    build_icons.SYMBOLS.update({0xE111: "project", 0xE112: "intersect"})
    build_icons.build("Mono", ("base","accent"))
    shutil.copyfile(Path(tmp)/"KPTProjection-Mono.otf", root/"KPTProjection-Mono.otf")
