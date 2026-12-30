"""Smoke-test the real, packaged plug-in via the SDK, without running its UI."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import gettempdir
from subprocess import run as invoke

from catalog import cleanup, entries, ours, registrations
from live import automation
from protocol import watch
from model import TEST_DIR, cast, connect, copy_fixture, require, test_part, workdir


def run(config):
    app = connect()
    sdk = automation(app)
    root = TEST_DIR.parent / config / "KptProjection"
    binary = (root / "KptProjection.rtw").resolve(strict=True)
    trace = Path(gettempdir()) / "KptProjection.log"
    require(not any(e.LibraryName in ("KptProjection","KptProbe") for e in entries(app)),
            "no previous registration")
    source = copy_fixture("Plate.m3d",workdir("load-"))
    messages = watch(trace)
    def inventory(stage):
        rows=list(entries(app))
        ours_only=[(x.LibraryManagerFolder or "-",x.Attach,x.UniqueId,x.AutoStartStatus)
                   for x in rows if x.LibraryName=="KptProjection"]
        print(stage,"rows",len(rows),"empty",sum(1 for x in rows if not x.LibraryName and not x.PathName),
              "plugin",ours_only)
    with test_part(app,source,allow_qa=True) as model:
        doc = cast(model, "IKompasDocument")
        require(not doc.Visible and doc.DocumentType==4,"own invisible part")
        before = registrations(app)
        inventory("before")
        try:
            registered = cast(app.LibraryManager.ProceduresLibraries.Add(str(binary), "Инструменты эскиза"),
                              "IProceduresLibrary")
            require(not registered.Attach and registered.AutoStartStatus==0, "detached test registration")
            require(len(ours(app,"KptProjection",binary))==1, "one new entry")
            inventory("added")
            for i in range(2):
                installed, = ours(app,"KptProjection",binary)
                try:
                    installed.Attach = True
                    token = installed.UniqueId
                    active = [e for e in entries(app) if e.LibraryName=="KptProjection"]
                    inventory("attached")
                    # The first load of a new path can also allocate a blank
                    # runtime slot. It has no folder and empties on detach.
                    require(registrations(app,excluding="KptProjection")==before,
                            "all other library registrations intact")
                    require(token and len(active) in (1,2) and all(e.Attach and e.UniqueId==token and
                            e.AutoStartStatus==0 and Path(e.PathName).resolve()==binary
                            for e in active), "one instance without autostart")
                    require(sorted(e.LibraryManagerFolder or "" for e in active)==
                            [""]*(len(active)-1)+["Инструменты эскиза"], "one folder")
                    require("#KPT Projection Base" in installed.IconsFont, "library font URI")
                    status = invoke([str(root.parent/"KptSetup.exe"),"status"],capture_output=True,
                                    encoding="utf-8",timeout=15,check=True)
                    require(str(binary).casefold() in status.stdout.casefold() and "True" in status.stdout,
                            "setup resolves active entry")
                    require(app.ActiveDocument._oleobj_==doc._oleobj_,"active hidden test part")
                    sketch_count = cast(model.TopPart,"IModelContainer").Sketchs.Count
                    sdk.ksExecuteKompasLibraryCommand(token,1)
                    require(not any(app.IsKompasCommandCheck(cmd) for cmd in (10107,10223)) and
                            cast(model.TopPart,"IModelContainer").Sketchs.Count==sketch_count,
                            "no action outside sketch")
                    print(config, i+1, installed.LibraryName, "one registration, one active instance")
                finally:
                    installed.Attach = False
                    inventory("detached")
                require(not installed.Attach and len(ours(app,"KptProjection",binary))==1 and
                        len(registrations(app))==len(before)+1,"one detached registration")
        finally:
            cleanup(app,"KptProjection",binary)
            inventory("after")
    require(registrations(app)==before,"all registration paths, folders and flags restored")
    require(not ours(app,"KptProjection",binary), "temporary entry gone")
    records = messages()
    require(records.count(" load KptProjection ")==records.count(" unload")==2, "two load/unload pairs")
    require(" start mode=" not in records and records.count(" start refused:")==2, "no sketch command started")
    print("PASS",config,"RTW")


if __name__=="__main__":
    args = ArgumentParser()
    args.add_argument("--release",action="store_true")
    run("Release" if args.parse_args().release else "Debug")
