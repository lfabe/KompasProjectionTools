"""Enter a visible QA sketch through v24 commands, never by simulating input."""
from argparse import ArgumentParser
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import gettempdir
from time import sleep

from catalog import cleanup, entries
from check_live import verify
from cycles import counters, fingerprint, test, until
from inspect_live import context
from link_probe import constraints
from live import automation
from protocol import watch
from fixtures import line
from model import (TEST_DIR, array, cast, connect, copy_fixture, edit, new_sketch, require,
                   test_part, workdir)

SKETCH = 20116
EDIT = 20054
EDIT_SELECTED = 40707
PROJECT = 10107
INTERSECT = 10223
LINE = 10005
FILE_CLOSE = 0xE102  # ksCMFileClose, ksConstants.h
TRACE = Path(gettempdir())/"KptProjection.log"
RELEASE = TEST_DIR.parent/"Release/KptProjection/KptProjection.rtw"


def vacant(app):
    require(app.Documents.Count == 0, "no documents open")
    require(not any(i.LibraryName in ("KptProjection","KptProbe") for i in entries(app)),
            "no existing registration of a test library")


def owns_model(app, model, path):
    return (app.Documents.Count == 1 and app.ActiveDocument and
            app.ActiveDocument._oleobj_ == model._oleobj_ and
            Path(model.PathName).resolve(strict=True) == path)


def owns_sketch(app, model, path):
    if app.Documents.Count != 2:
        return False
    active = app.ActiveDocument
    parent = app.Documents.Item(1)
    return (parent._oleobj_ == model._oleobj_ and active and active.DocumentType == 2 and
            active._oleobj_ == app.Documents.Item(0)._oleobj_ and
            Path(parent.PathName).resolve(strict=True) == path and
            cast(active,"IFragmentDocument").IsSketch and
            cast(parent,"IKompasDocument3D1").EditObject is not None)


def enter(app, model, path, *, profile=False):
    require(owns_model(app,model,path), "active test part")
    doc = cast(model,"IKompasDocument3D")
    sketches = cast(doc.TopPart,"IModelContainer").Sketchs
    index=0 if path.suffix.lower()==".a3d" else 1
    require(sketches.Count == index+1, "test sketch exists")
    target = sketches.Sketch(0 if profile else index)
    # Select the tree item once in 3D, before any plugin or sketch command.
    selection = doc.SelectionManager
    if array(selection.SelectedObjects):
        selection.UnselectAll()
        require(not array(selection.SelectedObjects),"clear the previous QA selection")
    require(selection.Select(target) and selection.IsSelected(target), "select target sketch")
    require(len(array(selection.SelectedObjects))==1,"only the target selected")
    available = [c for c in (EDIT_SELECTED,EDIT) if app.IsKompasCommandEnable(c)]
    print("enabled edit commands", available, flush=True)
    require(available and not app.IsKompasCommandCheck(SKETCH), "native sketch editor available")
    require(owns_model(app,model,path) and app.ExecuteKompasCommand(available[0],True),
            "open test sketch")
    try:
        until(lambda: owns_sketch(app,model,path) and app.IsKompasCommandCheck(SKETCH),
              "interactive sketch context")
    except AssertionError:
        print("documents",app.Documents.Count,"check",app.IsKompasCommandCheck(SKETCH),
              "selection",selection.IsSelected(target),"edit",bool(cast(model,"IKompasDocument3D1").EditObject))
        raise
    current = cast(model,"IKompasDocument3D1").EditObject
    require(cast(current,"ISketch")._oleobj_==target._oleobj_, "expected edited sketch")
    print("read-only",model.ReadOnly,app.ActiveDocument.ReadOnly,
          "projection enabled",app.IsKompasCommandEnable(PROJECT))


def leave(app, model, path):
    require(owns_sketch(app,model,path), "own sketch before exit")
    for command in (PROJECT,INTERSECT,LINE):
        if app.IsKompasCommandCheck(command):
            require(owns_sketch(app,model,path) and app.ExecuteKompasCommand(command,True),
                    "stop active test command")
            until(lambda: not app.IsKompasCommandCheck(command), "command stopped")
    require(owns_sketch(app,model,path) and app.IsKompasCommandCheck(SKETCH)
            and app.IsKompasCommandEnable(SKETCH), "verified editor before exit")
    require(app.ExecuteKompasCommand(SKETCH,True), "leave test sketch")
    until(lambda: owns_model(app,model,path), "return to model")


@contextmanager
def visible(app, name, *, read_only=False, closes_inside=False):
    vacant(app)
    path = copy_fixture(name,workdir("gui-"),"KptPlate").resolve(strict=True)
    require(path.parent.parent==TEST_DIR.resolve() and path.parent.name.startswith("gui-"),
            "new QA directory")
    print("fixture",name,path.parent.name,flush=True)
    if name=="Pair.a3d":
        with test_part(app,path) as assembly:
            instances=assembly.TopPart.Parts
            require(instances.Count==2 and all(
                (path.parent/instances.Part(i).FileName).resolve(strict=True)==path.parent/"Plate.m3d"
                for i in range(2)), "local QA components")
            with edit(new_sketch(assembly)) as drawing:
                line(drawing,(28.,89.),(60.,89.))
            cast(assembly,"IKompasDocument").Save()
    model = app.Documents.Open(str(path),True,read_only)
    require(model and model.Visible and owns_model(app,model,path), "visible copy")
    try:
        require(bool(model.ReadOnly)==read_only,"model access as requested")
        enter(app,model,path)
        yield model,path
    finally:
        if owns_sketch(app,model,path):
            leave(app,model,path)
        if app.Documents.Count or not closes_inside:
            require(owns_model(app,model,path) and model.Close(0), "close test copy without saving")
        until(lambda: app.Documents.Count==0, "empty test host")
        vacant(app)


def checked_line(drawing,length):
    item, = [cast(o,"ILineSegment") for o in array(drawing.Objects(1))]
    require(abs(item.X1-28)<1.e-7 and abs(item.X2-item.X1-length)<1.e-7
            and all(abs(y-89)<1.e-7 for y in (item.Y1,item.Y2)) and item.Style==1
            and any(c.ConstraintType==3 and c.Valid for c in constraints(item)),
            "original constrained line")
    return item


def resize_line(app,model,path):
    require(owns_sketch(app,model,path) and not model.ReadOnly and
            app.IsKompasCommandCheck(SKETCH) and app.IsKompasCommandEnable(LINE) and
            not any(app.IsKompasCommandCheck(c) for c in (PROJECT,INTERSECT,LINE)),
            "writable test model, idle sketch")
    _,_,_,drawing=context()
    before = fingerprint(drawing)
    item=checked_line(drawing,32.)
    oid=cast(item,"IDrawingObject1").Id
    item.X2=64.
    require(item.Update(),"change QA line to 36 mm")
    require(cast(checked_line(drawing,36.),"IDrawingObject1").Id==oid and fingerprint(drawing)==before,
            "same objects, style and valid constraints after edit")
    print("PASS segment",oid,"32 -> 36 mm, horizontal, style 1")


def compare():
    app=connect()
    for name,read_only in [("Existing.m3d",False),("Mixed.m3d",False),("Existing.m3d",True)]:
        with visible(app,name,read_only=read_only) as (model,path):
            def report(stage):
                require(owns_sketch(app,model,path),"own test sketch")
                fragment=cast(app.ActiveDocument,"IKompasDocument2D1")
                print(stage,"model/fragment read-only",model.ReadOnly,app.ActiveDocument.ReadOnly,
                      "undo enabled",fragment.EnableUndo,"enabled", [c for c in
                      (PROJECT,INTERSECT,LINE,SKETCH) if app.IsKompasCommandEnable(c)])
            report("before")
            if not read_only and app.IsKompasCommandEnable(PROJECT):
                require(app.ExecuteKompasCommand(PROJECT,True),"native projection")
                until(lambda: app.IsKompasCommandCheck(PROJECT),"native projection")
                report("active")
                require(app.ExecuteKompasCommand(PROJECT,True),"stop native projection")
                until(lambda: not app.IsKompasCommandCheck(PROJECT),"native projection end")
                report("after")
                if name=="Existing.m3d":
                    resize_line(app,model,path)


@contextmanager
def attached(app,model,path):
    require(owns_sketch(app,model,path) and not any(i.LibraryName in ("KptProjection","KptProbe")
            for i in entries(app)), "unmodified test host")
    sdk=automation(app)
    token=sdk.ksAttachKompasLibrary(str(RELEASE.resolve(strict=True)))
    require(token,"load Release")
    try:
        yield sdk,token
    finally:
        require(sdk.ksDetachKompasLibrary(token),"unload Release")
        cleanup(app,"KptProjection",RELEASE)


def invoke(app,model,path,sdk,token,*,refuse=False):
    require(owns_sketch(app,model,path) and not any(app.IsKompasCommandCheck(c)
            for c in (PROJECT,INTERSECT,LINE)), "same idle sketch")
    records=watch(TRACE)
    sdk.ksExecuteKompasLibraryCommand(token,1)
    until(lambda: " start " in records(),"RTW entry")
    if refuse:
        require("start refused:" in records() and "start mode" not in records() and
                not app.IsKompasCommandCheck(PROJECT),"no projection in a read-only model")
        print("PASS read-only model refused")
    else:
        require("start refused:" not in records(),"reopened sketch accepted")
        until(lambda: app.IsKompasCommandCheck(PROJECT),"native selection")
    return records


def test_access(app):
    for read_only in (True,False):
        with visible(app,"Existing.m3d",read_only=read_only) as (model,path):
            _,_,_,drawing=context()
            before=fingerprint(drawing)
            with attached(app,model,path) as (sdk,token):
                events=invoke(app,model,path,sdk,token,refuse=read_only)
                if not read_only:
                    require(owns_sketch(app,model,path) and app.ExecuteKompasCommand(PROJECT,True),
                            "stop projection")
                    until(lambda: " stopped" in events(),"teardown")
                require(owns_sketch(app,model,path) and fingerprint(drawing)==before,
                        "untouched primitives")
                if not read_only:
                    resize_line(app,model,path)


def test_transitions(app,name):
    with visible(app,name) as (model,path):
        _,_,_,drawing=context()
        before=fingerprint(drawing)
        def checked(command):
            return [c for c in (PROJECT,INTERSECT,LINE) if app.IsKompasCommandCheck(c)]==(
                [command] if command else [])
        def transition(to):
            require(owns_sketch(app,model,path) and app.IsKompasCommandEnable(to) and
                    app.ExecuteKompasCommand(to,True),"switch to command "+str(to))
            until(lambda: checked(to),"only command "+str(to))
        def intact():
            require(owns_sketch(app,model,path) and fingerprint(drawing)==before and
                    not cast(app.ActiveDocument,"IKompasDocument2D1").UndoContainer,
                    "unchanged QA sketch and closed history")
        with attached(app,model,path) as (sdk,token):
            events=invoke(app,model,path,sdk,token)
            transition(INTERSECT)
            transition(PROJECT)
            intact()
            print(name,"projection, intersection, projection",flush=True)
            require(" stopped" not in events() and " activate 10223" in events(),
                    "one session through the native switch")
            transition(LINE)
            until(lambda: " stopped" in events(),"teardown before other command")
            require(checked(LINE) and events().count(" stopped")==1,"other command still active")
            intact()
            require(app.ExecuteKompasCommand(LINE,True),"end native line")
            until(lambda: checked(0),"idle sketch")
            print("PASS",name,"handoff to line")
            events=invoke(app,model,path,sdk,token)
        until(lambda: checked(0) and " stopped" in events(),"unload while selecting")
        intact()
        require(events().count(" stopped")==1,"one stop during unload")
        print("PASS",name,"active unload")


def next_part(app):
    with visible(app,"Existing.m3d") as (model,path):
        require(owns_sketch(app,model,path) and not app.IsKompasCommandCheck(PROJECT),
                "idle next part")
        resize_line(app,model,path)
    print("PASS next model opens, edits and closes")


def close_tab(app,model,path):
    # Never call IKompasDocument.Close on a 3D parent with an open sketch.
    # On 24.0.7.2919 the next editor can crash even without a library.
    require(owns_sketch(app,model,path) and not model.Changed and not app.ActiveDocument.Changed,
            "only an unchanged disposable file")
    require(app.IsKompasCommandEnable(FILE_CLOSE) and app.ExecuteKompasCommand(FILE_CLOSE,True),
            "built-in File > Close")
    until(lambda: app.Documents.Count==0,"no remaining QA document")


def native_exit(app, *, direct=False):
    with visible(app,"Mixed.m3d",closes_inside=direct) as (model,path):
        verify(path.parent.name,"mixed")
        require(owns_sketch(app,model,path) and app.IsKompasCommandEnable(PROJECT)
                and app.ExecuteKompasCommand(PROJECT,True),"native selection")
        until(lambda: app.IsKompasCommandCheck(PROJECT),"projection active")
        if direct:
            close_tab(app,model,path)
        else:
            require(owns_sketch(app,model,path) and app.IsKompasCommandCheck(SKETCH)
                    and app.IsKompasCommandEnable(SKETCH) and app.ExecuteKompasCommand(SKETCH,True),
                    "leave active sketch without RTW")
            until(lambda: owns_model(app,model,path),"model after native exit")
    next_part(app)
    print("PASS native", "close" if direct else "exit", "without plugin")


def test_exit(app,action):
    with visible(app,"Mixed.m3d",closes_inside=action in ("close","retained")) as (model,path):
        verify(path.parent.name,"mixed")
        with attached(app,model,path) as (sdk,token):
            events=invoke(app,model,path,sdk,token)
            require(owns_sketch(app,model,path) and not model.ReadOnly and
                    app.IsKompasCommandCheck(PROJECT),"ownership at exit")
            if action=="switch":
                peer_path=copy_fixture("Plate.m3d",workdir("gui-"),"Other").resolve(strict=True)
                other=app.Documents.Open(str(peer_path),True,False)
                require(other and Path(other.PathName).resolve()==peer_path,"second QA copy")
                try:
                    until(lambda: app.ActiveDocument._oleobj_==other._oleobj_,"other copy active")
                    until(lambda: " stopped" in events(),"command stopped on document switch")
                    require(not other.Changed and not app.IsKompasCommandCheck(PROJECT) and
                            not app.IsKompasCommandCheck(INTERSECT),"no selection or write to other part")
                finally:
                    require(Path(other.PathName).resolve()==peer_path and other.Close(0),"close other QA copy")
                until(lambda: owns_sketch(app,model,path),"original sketch active")
                verify(path.parent.name,"mixed")
                require(not app.IsKompasCommandCheck(PROJECT),"no leftover projection")
            elif action in ("exit","retained"):
                require(app.IsKompasCommandCheck(SKETCH) and app.IsKompasCommandEnable(SKETCH)
                        and app.ExecuteKompasCommand(SKETCH,True),"exit the active sketch")
                until(lambda: owns_model(app,model,path),"model after exit")
                if action=="retained":
                    until(lambda: " stopped" in events(),"stop before close")
                    require(owns_model(app,model,path) and model.Close(0),"close before unloading")
                    until(lambda: app.Documents.Count==0,"no documents after close")
            elif action=="close":
                close_tab(app,model,path)
            else:
                raise ValueError("unrecognized action")
            until(lambda: " stopped" in events(),"stop at "+action)
            require(events().count(" stopped")==1 and " built=" not in events() and
                    "exception" not in events(), "one stop, no writes or exceptions")
        require(events().count(" stopped")==1,"idempotent unload")
    next_part(app)
    print("PASS",action,"with active command and model closed",flush=True)


def test_two_sketches(app, *, undo):
    with visible(app,"Existing.m3d") as (model,path):
        with attached(app,model,path) as (sdk,token):
            for profile in (False,True):
                if profile:
                    enter(app,model,path,profile=True)
                _,_,_,drawing=context()
                before=fingerprint(drawing)
                require(len(array(drawing.Objects(2)))==(4 if profile else 1),
                        "distinct sketch contents")
                events=invoke(app,model,path,sdk,token)
                require(owns_sketch(app,model,path) and app.ExecuteKompasCommand(PROJECT,True),
                        "end projection on current sketch")
                until(lambda: " stopped" in events(),"one command end before editing")
                require(events().count(" stopped")==1 and before==fingerprint(drawing),
                        "same sketch after command end")
                if undo and not profile:
                    resize_line(app,model,path)
                    require(owns_sketch(app,model,path) and app.IsKompasCommandEnable(10211)
                            and app.ExecuteKompasCommand(10211,True),"undo line edit")
                    until(lambda: app.IsKompasCommandEnable(10212),"redo available")
                    checked_line(drawing,32.)
                    resize_line(app,model,path)
                drawing=None
                leave(app,model,path)
            require(owns_model(app,model,path) and path.parent.parent==TEST_DIR.resolve(),
                    "only QA part may be saved")
            model.Save()
    with test_part(app,path) as doc:
        sketches = cast(doc.TopPart,"IModelContainer").Sketchs
        require(sketches.Count==2,"two sketches saved")
        with edit(sketches.Sketch(1)) as drawing:
            checked_line(drawing,36. if undo else 32.)
    print("PASS two sketches, save, close, reopen, Undo and edit",undo,flush=True)


def native_cycles(app,model,path,count):
    _,_,_,drawing=context()
    before=fingerprint(drawing)
    print("native only, PID, handles, private MiB at start",counters())
    for i in range(count):
        for active in (True,False):
            require(owns_sketch(app,model,path) and bool(app.IsKompasCommandCheck(PROJECT))!=active
                    and app.IsKompasCommandEnable(PROJECT) and app.ExecuteKompasCommand(PROJECT,True),
                    "toggle native projection on QA sketch")
            until(lambda: bool(app.IsKompasCommandCheck(PROJECT))==active,"native projection toggle")
        require(before==fingerprint(drawing) and
                not cast(app.ActiveDocument,"IKompasDocument2D1").UndoContainer,
                "unchanged native sample")
        if i==0 or (i+1)%10==0 or i+1==count:
            print(f"{i+1}/{count} native",counters(),flush=True)
    print("PASS native",count,"cycles without plugin")


def test_cycles(app,count,*,native=False,compare_memory=False):
    def idle(stage):
        if not compare_memory or not counters():
            return
        # Sample the host after it has time to reclaim temporary UI objects.
        # These waits are in the QA process only, outside all command timings.
        for elapsed,pause in ((5,5),(20,15)):
            sleep(pause)
            require(owns_sketch(app,model,path),"idle test context")
            print(f"host idle {elapsed}s after {stage}",counters(),flush=True)
    with visible(app,"Mixed.m3d") as (model,path):
        verify(path.parent.name,"mixed")
        if native:
            native_cycles(app,model,path,count)
        else:
            test(count,"Release")
        if compare_memory:
            idle("RTW")
            native_cycles(app,model,path,count)
            idle("native")
            test(count,"Release")
            idle("RTW")
        require(owns_sketch(app,model,path),"same sketch after cycles")
        verify(path.parent.name,"mixed")
    print("PASS visible copy closed and RTW detached")
    print("host PID, handles, private MiB after closing the copy",counters())


def run(count):
    app = connect()
    print("Release",sha256(RELEASE.read_bytes()).hexdigest(),flush=True)
    test_access(app)
    for name in ("Existing.m3d","Pair.a3d"):
        test_transitions(app,name)
    for action in ("switch","exit","retained","close"):
        test_exit(app,action)
    for undo in (False,True):
        test_two_sketches(app,undo=undo)
    test_cycles(app,count)


if __name__=="__main__":
    parser=ArgumentParser()
    parser.add_argument("--count",type=int,default=50)
    cases=parser.add_mutually_exclusive_group()
    cases.add_argument("--compare",action="store_true")
    cases.add_argument("--transitions",choices=("Existing.m3d","Pair.a3d"))
    cases.add_argument("--exit",choices=("switch","exit","close","native","native-close","retained"))
    cases.add_argument("--two-sketches",choices=("clean","undo"))
    cases.add_argument("--cycles",action="store_true")
    cases.add_argument("--native-cycles",action="store_true")
    cases.add_argument("--resources",action="store_true")
    args=parser.parse_args()
    if not 1 <= args.count <= 100:
        parser.error("Use between 1 and 100 cycles")
    if args.compare:
        compare()
    elif args.transitions:
        test_transitions(connect(),args.transitions)
    elif args.exit in ("native","native-close"):
        native_exit(connect(),direct=args.exit=="native-close")
    elif args.exit:
        test_exit(connect(),args.exit)
    elif args.two_sketches:
        test_two_sketches(connect(),undo=args.two_sketches=="undo")
    elif args.cycles or args.native_cycles or args.resources:
        test_cycles(connect(),args.count,native=args.native_cycles,compare_memory=args.resources)
    else:
        run(args.count)
