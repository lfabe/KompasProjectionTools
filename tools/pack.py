"""Create and verify the two 0.x preview archives. Never install anything."""
from hashlib import sha256
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import unquote
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tests"))
from package import PAYLOAD, check, check_interaction, verify

RELEASE = ROOT/"out/Release"
OUTPUT = ROOT/"dist"
TOP = [".gitattributes",".gitignore","README.md","Техническое задание v2.md","build.ps1"]
FIXTURES = {"Centers.m3d","Existing.m3d","Grid.m3d","Inclined.m3d",
            "Mixed.m3d","Pair.a3d","Plate.m3d","Slot.m3d"}
TYPES = {
    "docs": {".md",".otf",".png",".ps1",".py",".svg"},
    "resources": {".otf",".py",".rc",".svg",".xml"},
    "src": {".cpp",".h",".hpp"},
    "tests": {".a3d",".cpp",".cs",".hpp",".m3d",".md",".ps1",".py",".xml"},
    "tools": {".cs",".py"},
}


def sources():
    result = {p: ROOT/p for p in TOP}
    for folder, types in TYPES.items():
        for path in (ROOT/folder).rglob("*"):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            if path.parent == ROOT/"docs/validation" and path.suffix.lower() == ".txt":
                continue  # Local diagnostic output can contain paths and model identifiers.
            if path.suffix.lower() in {".m3d",".a3d"}:
                check(path.parent == ROOT/"tests/models" and path.name in FIXTURES,
                      "unreviewed KOMPAS model "+str(path))
            check(path.suffix.lower() in types and not path.name.startswith("."),
                  "unexpected source file "+str(path))
            result[path.relative_to(ROOT).as_posix()] = path
    for item in ("src/Entry.cpp","tests/kompas/Probe.cpp","tests/kompas/suite.py",
                 "tests/models/Plate.m3d","tests/models/Pair.a3d","resources/KptProjection.xml",
                 "tools/Setup.cs","docs/acceptance.md","docs/experiments.md"):
        check(item in result,"missing source "+item)
    for src in result.values():
        if src.suffix != ".md":
            continue
        for link in re.findall(r"\]\(([^)]+)\)",src.read_text(encoding="utf-8")):
            if link.startswith(("https://","#")):
                continue
            dest = (src.parent/unquote(link.split("#")[0])).resolve()
            check(dest in result.values() or any(dest in p.parents for p in result.values()),
                  "broken link "+str(src)+" -> "+link)
    return result


def payload():
    folder = RELEASE/"KptProjection"
    verify(folder)
    check_interaction()
    check(b"intentional QA failure" not in (folder/"KptProjection.rtw").read_bytes(),"test injection")
    files = {"KptProjection/"+s:folder/s for s in PAYLOAD}
    files["KptSetup.exe"] = RELEASE/"KptSetup.exe"
    files["INSTALL.md"] = ROOT/"docs/INSTALL.md"
    files["ui-v2/packaged-icons.png"] = ROOT/"docs/ui-v2/packaged-icons.png"
    for filename in ("Plate.m3d","Centers.m3d","Mixed.m3d"):
        files["examples/"+filename] = ROOT/"tests/models"/filename
    return files


def create(name, files, binary):
    content = {}
    for key,path in sorted(files.items()):
        check(not path.is_symlink() and path.resolve(strict=True).is_relative_to(ROOT),
              "non-local file "+str(path))
        identifier = PurePosixPath(key)
        check(not identifier.is_absolute() and ".." not in identifier.parts and "\\" not in key,
              "unsafe entry "+key)
        content[key] = path.read_bytes()
    check(len({key.casefold() for key in content})==len(content), "case-insensitive name collision")
    hashes = "".join(f"{sha256(data).hexdigest()}  {key}\n" for key,data in content.items())
    content["SHA256SUMS.txt"] = hashes.encode("utf-8")
    with TemporaryDirectory(prefix="pack-",dir=ROOT/"out") as temp:
        archive = Path(temp)/name
        with ZipFile(archive,"w") as z:
            for key,data in content.items():
                z.writestr(ZipInfo(key),data,compress_type=ZIP_DEFLATED,compresslevel=9)
        with ZipFile(archive) as z:
            check(z.testzip() is None and z.namelist()==list(content),"damaged archive")
            check(all(z.read(k)==data for k,data in content.items()), "archive mismatch")
            if binary:
                unpack = Path(temp)/"Копия пакета"
                z.extractall(unpack)
                verify(unpack/"KptProjection")
                subprocess.run([str(unpack/"KptSetup.exe"),"check"],check=True)
        dest = OUTPUT/name
        archive.replace(dest)
    print(dest, dest.stat().st_size, "bytes")
    return sha256(dest.read_bytes()).hexdigest()+"  "+name+"\n"


def main():
    version = (ROOT/"src/Version.h").read_text(encoding="utf-8")
    ver = re.search(r'#define KPT_VERSION "(\d+\.\d+\.\d+)"',version).group(1)
    check(ver+" preview" in (ROOT/"docs/INSTALL.md").read_text(encoding="utf-8"),"installer guide version")
    prefix = f"KptProjection-{ver}-preview"
    src, plugin = sources(), payload()
    OUTPUT.mkdir(exist_ok=True)
    sums = create(prefix+"-win-x64.zip",plugin,True)
    sums += create(prefix+"-src.zip",src,False)
    (OUTPUT/"SHA256SUMS.txt").write_text(sums,encoding="ascii")
    print(sums.strip())


if __name__=="__main__":
    main()
