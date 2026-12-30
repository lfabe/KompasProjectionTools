"""Inventory and scoped teardown of temporary RTW entries created during SDK tests."""
from argparse import ArgumentParser
from pathlib import Path
from model import TEST_DIR, cast, connect, require


def entries(app):
    libs = app.LibraryManager.ProceduresLibraries
    for i in range(libs.Count):
        item = cast(libs.Item(i),"IProceduresLibrary")
        if item:
            yield item


def registrations(app, *, excluding=None):
    """Capture each configured row, including duplicates. Ignore blank slots only."""
    configured=[]
    for item in entries(app):
        name=item.LibraryName or ""
        if name==excluding:
            continue
        path=item.PathName or ""
        folder=item.LibraryManagerFolder or ""
        if not name and not path and not folder and not item.Attach and item.AutoStartStatus==0:
            continue
        configured.append((name,path,folder,bool(item.Attach),item.AutoStartStatus))
    return sorted(configured)


def ours(app, name, path):
    path = Path(path).resolve(strict=True)
    require(path.is_relative_to(TEST_DIR.parent.resolve()), "owned binary below out")
    return [item for item in entries(app) if item.LibraryName==name
            and item.PathName and Path(item.PathName).resolve()==path]


def cleanup(app, name, path):
    """Delete only an inactive, non-autostart entry introduced by this test."""
    target = Path(path).resolve(strict=True)
    require(name in ("KptProbe","KptProjection") and target.name == name+".rtw",
            "recognized QA module")
    for item in ours(app,name,target):
        require(not item.Attach and item.AutoStartStatus == 0,"test module is detached")
        require(item.Delete(),"remove temporary catalog entry")


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--remove-test",choices=("debug-probe","debug-plugin","release","release-probe"))
    options = parser.parse_args()
    app = connect()
    if options.remove_test:
        target = {"debug-probe":"Debug-Probe/KptProbe.rtw",
                  "debug-plugin":"Debug/KptProjection/KptProjection.rtw",
                  "release-probe":"Release-Probe/KptProbe.rtw",
                  "release":"Release/KptProjection/KptProjection.rtw"}[options.remove_test]
        path = TEST_DIR.parent / target
        cleanup(app,path.stem,path)
    for item in entries(app):
        stem = Path(item.PathName or "").stem.lower()
        if stem.startswith(("kptprobe","kptprojection","kscp","projectionwithcenters")):
            print(item.LibraryName,item.PathName,"attached",item.Attach,"autostart",item.AutoStartStatus)
