"""Build both configurations using only the freshly extracted source archive."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from subprocess import run
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from package import ROOT, check, verify


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def check_sources(root):
    lines = (root/"SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
    expected = {line[66:]:line[:64] for line in lines}
    actual = {p.relative_to(root).as_posix():digest(p) for p in root.rglob("*")
              if p.is_file() and p!=root/"SHA256SUMS.txt"}
    check(len(lines)==len(expected) and expected==actual,"archive contents")


def execute(cwd, *cmd):
    run(cmd, cwd=cwd, check=True)


def check_binary(manifest):
    line, = [s for s in manifest if s.endswith("-win-x64.zip")]
    archive=(ROOT/"dist"/line[66:]).resolve(strict=True)
    check(archive.parent==(ROOT/"dist").resolve() and line[:64]==digest(archive),"binary SHA-256")
    with ZipFile(archive) as z:
        check([p for p in z.namelist() if p.lower().endswith(".rtw")]==["KptProjection/KptProjection.rtw"],
              "one release RTW in the distribution")
        for model in ("Plate.m3d","Centers.m3d","Mixed.m3d"):
            name="examples/"+model
            check(name in z.namelist() and z.read(name)==(ROOT/"tests/models"/model).read_bytes(),
                  "missing or outdated sample " + model)
        payload = [p for p in z.namelist() if p!="SHA256SUMS.txt"]
        verified = [sha256(z.read(name)).hexdigest()+"  "+name for name in payload]
        check(verified==z.read("SHA256SUMS.txt").decode("utf-8").splitlines(),"binary contents")
        print("PASS single plugin, examples and binary hashes")


def clean(fonts):
    manifest = (ROOT/"dist/SHA256SUMS.txt").read_text(encoding="ascii").splitlines()
    check_binary(manifest)
    line, = [s for s in manifest if s.endswith("-src.zip")]
    archive = (ROOT/"dist"/line[66:]).resolve(strict=True)
    check(archive.parent==(ROOT/"dist").resolve() and line[:64]==digest(archive),"source SHA-256")
    work = ROOT/"out"
    work.mkdir(exist_ok=True)
    check(work.resolve().parent==ROOT,"unexpected build tree")
    with TemporaryDirectory(prefix="Новая сборка ",dir=work) as tmp:
        root = Path(tmp).resolve()
        check(root.parent==work.resolve(),"unexpected extraction path")
        with ZipFile(archive) as z:
            for name in z.namelist():
                check((root/name).resolve().is_relative_to(root) and ":" not in name,
                      "non-local archive entry")
            z.extractall(root)
        check_sources(root)
        check(not (root/"out").exists() and not list(root.rglob("*.rtw")),"stale binaries")
        execute(root,sys.executable,"-B","tests/kompas/test_protocol.py")
        if fonts:
            execute(root,sys.executable,"-B","docs/ui-v2/build_icons.py")
            execute(root,sys.executable,"-B","resources/build_modes.py")
            check_sources(root)  # all four regenerated OTFs must be identical
            print("PASS regenerated fonts")
        for cfg in ("Debug","Release"):
            execute(root,"pwsh","-NoProfile","-File","build.ps1","-Configuration",cfg)
            verify(root/"out"/cfg/"KptProjection",fonts)
            print("PASS clean",cfg)
        execute(root,sys.executable,"-B","-X","utf8","tools/pack.py")
        check(digest(root/"dist"/archive.name)==digest(archive),"source archive not repeatable")
        print("PASS source round trip")


if __name__=="__main__":
    args=ArgumentParser()
    args.add_argument("--fonts",action="store_true")
    clean(args.parse_args().fonts)
