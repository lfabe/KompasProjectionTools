"""Interactive integration test. Use a vacant, already running v24 process."""
from argparse import ArgumentParser
from pathlib import Path
import pythoncom as com
from win32com.client import dynamic

from model import TEST_DIR, cast, connect, copy_fixture, workdir
from catalog import cleanup, entries
from link_probe import report


def inspect(app):
    active = app.ActiveDocument
    print("documents", app.Documents.Count, "active", active.DocumentType if active else None,
          "native", [app.IsKompasCommandCheck(i) for i in [10107, 10223]])
    if not active or active.DocumentType != 2:
        return
    fragment = cast(active, "IFragmentDocument")
    if fragment.IsSketch:
        view = cast(active, "IKompasDocument2D").ViewsAndLayersManager.Views.ActiveView
        report(cast(view, "IDrawingContainer"), "sketch")


def automation(app):
    api5 = dynamic.Dispatch(com.GetActiveObject("KOMPAS.Application.5").QueryInterface(com.IID_IDispatch))
    api5._FlagAsMethod("ksGetApplication7", "ksAttachKompasLibrary",
                       "ksDetachKompasLibrary", "ksExecuteKompasLibraryCommand")
    peer = cast(api5.ksGetApplication7(), "IApplication")
    if peer._oleobj_ != app._oleobj_:
        raise RuntimeError("KOMPAS API objects refer to different instances")
    return api5


def run():
    parser = ArgumentParser()
    parser.add_argument("--release", action="store_true")
    parser.add_argument("--native", action="store_true", help="run a built-in command control without any RTW")
    parser.add_argument("--fixture", default="Plate.m3d")
    parser.add_argument("--failure",choices=("Style","SecondLink","Exception"))
    args = parser.parse_args()
    if args.native and (args.release or args.failure):
        parser.error("native mode does not use a plugin build")
    config = "Release" if args.release else "Debug"
    if args.failure:
        if args.release:
            parser.error("faults only work in Debug")
        config += "-"+args.failure
    binary = TEST_DIR.parent / config / "KptProjection/KptProjection.rtw"
    if not args.native and not binary.is_file():
        raise FileNotFoundError(binary)
    app = connect()
    if app.Documents.Count:
        raise RuntimeError("Start with no open documents")
    api5 = None if args.native else automation(app)
    if any(item.LibraryName in ("KptProjection","KptProbe") for item in entries(app)):
        raise RuntimeError("Use a test host without a prior registration of KptProjection or KptProbe")
    test = copy_fixture(args.fixture,workdir("gui-"),"KptPlate")
    print("fixture", test)
    doc = app.Documents.Open(str(test), True, False)
    if not doc or Path(doc.PathName).resolve() != test.resolve():
        raise RuntimeError("Could not open test copy")
    lib = 0
    try:
        inspect(app)
        if args.native:
            print("native control, no RTW")
        else:
            lib = api5.ksAttachKompasLibrary(str(binary))
            print("attached", lib)
            if not lib:
                raise RuntimeError("SDK did not attach the test RTW")
        commands = "inspect / save / close" if args.native else "run / inspect / attach / detach / save / close"
        while True:
            cmd = input("test [" + commands + "] > ").strip()
            if cmd == "close":
                break
            if cmd == "inspect":
                inspect(app)
            if cmd == "save" and app.Documents.Count == 1 and Path(doc.PathName).resolve() == test.resolve():
                doc.Save()
                print("saved", test)
            if cmd == "detach" and lib:
                if api5.ksDetachKompasLibrary(lib):
                    print("detached", lib)
                    lib = 0
                    cleanup(app,"KptProjection",binary)
            if cmd == "attach" and not args.native and not lib:
                lib = api5.ksAttachKompasLibrary(str(binary))
                print("attached", lib)
            if cmd == "run" and lib:
                print("execute", api5.ksExecuteKompasLibraryCommand(lib, 1))
    finally:
        if lib:
            print("detached", api5.ksDetachKompasLibrary(lib))
        if not args.native:
            cleanup(app,"KptProjection",binary)
        if app.Documents.Count == 1 and Path(doc.PathName).resolve() == test.resolve():
            print("closed", doc.Close(0))


if __name__ == "__main__":
    run()
