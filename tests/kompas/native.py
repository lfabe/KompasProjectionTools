"""Run the production C++ builder on invisible copies via a separate, non-UI RTW."""
from argparse import ArgumentParser
from contextlib import contextmanager
from pathlib import Path
from time import monotonic
from catalog import cleanup, entries
from live import automation
from model import (TEST_DIR, array, cast, connect, copy_fixture, edit, extrude, model_objects,
                   new_sketch, only_qa_sketch, require, save, test_part, workdir)
from fixtures import line, circle as profile_circle
from link_probe import constraints, objects
from check_saved import snapped, xy, verify_saved
from check_motion import move_sources

MODELS = {"plate":"Plate.m3d", "slot":"Slot.m3d", "inclined":"Inclined.m3d", "pair":"Pair.a3d",
          "grid":"Grid.m3d", "existing":"Existing.m3d", "mixed":"Mixed.m3d", "reuse":"Plate.m3d",
          "fault":"Existing.m3d","sequence":"Plate.m3d","reverse":"Plate.m3d",
          "overlap":"Pair.a3d","foreign":"Plate.m3d","ambiguous":"Plate.m3d","rotated":"Pair.a3d"}

ASSEMBLY = ("pair","overlap","rotated")
SIDE = ("side-edge","side-face","side-prior","side-offset","side-left")


def make_side(app,folder):
    with test_part(app,allow_qa=True) as doc:
        profile = new_sketch(doc,cast(doc.TopPart,"IPart7").DefaultObject(3))
        with edit(profile) as drawing:
            corners=[(-45.,-55.),(-45.,55.),(45.,55.),(45.,-55.)]
            for a,b in zip(corners,corners[1:]+corners[:1]):
                line(drawing,a,b)
            for pos,r in (((24.,0.),7.),((-10.,37.),5.),((-4.,-38.),11.)):
                profile_circle(drawing,pos,r)
        extrude(doc,profile)
        return save(doc,"Input",folder)


def place_side(doc,which):
    body=cast(doc.TopPart,"IModelContainer").Extrusions.Extrusion(0)
    for obj in model_objects(body,6):
        face=cast(obj,"IFace")
        if len(array(face.Loops))!=4:
            continue
        holes=[cast(e,"IEdge") for e in array(face.LimitingEdges) if cast(e,"IEdge").IsPeriodic]
        if len(holes)==3 and abs(holes[0].MathCurve.GetCentre()[-3])>9.:
            sketch=new_sketch(doc,face)
            if which in ("side-offset","side-left"):
                require(sketch.SetLocation(6.,8.),"relocate side sketch")
            sketch.LeftHandedCS=which=="side-left"
            sketch.Angle={"side-offset":90.,"side-left":30.}.get(which,180.)
            require(sketch.Update(),"turn side sketch")
            return
    raise RuntimeError("Side plane missing")


@contextmanager
def hidden(app, file):
    with test_part(app,file,allow_qa=True) as doc:
        require(not cast(doc,"IKompasDocument").Visible, "hidden model required")
        if file.suffix.lower()==".a3d":
            for i in range(2):
                ref = Path(doc.TopPart.Parts.Part(i).FileName)
                local = (file.parent/ref).resolve(strict=True)
                require(local==(file.parent/"Plate.m3d").resolve(), "local copy of each assembly instance")
        yield doc


def expected(which, *, offset=130.):
    # Coordinates measured on the native v24 face projection, independently
    # of the C++ transform under test.
    if which=="side-offset":
        return [(-8.,-18.),(29.,16.),(-46.,10.)]
    if which=="side-left":
        return [(-11.5884573,-15.9282032),(-0.6435935,33.1147367),(31.660254,-34.8371686)]
    if which in SIDE:
        return [(-24.,0.),(10.,-37.),(4.,38.)]
    if which=="slot":
        return [(22.,22.)]
    if which=="rotated":
        return [(26.,18.),(offset-18.,26.)]
    if which in ASSEMBLY:
        return [(26.,18.),(26.+offset,18.)]
    if which in ("grid","grid-edges"):
        return [(float(x),float(y)) for x in range(5,200,10) for y in range(5,120,10)]
    if which in ("reuse","reverse"):
        return [(26.,18.)]
    return [(26.,18.),(26.,51.),(70.,18.),(70.,51.)]


def edge_report(refs):
    def describe(item):
        if not item.Valid:
            return "invalid"
        edge=cast(item,"IEdge")
        if edge.IsPeriodic:
            curve=edge.MathCurve
            return ("circle",*curve.GetCentre()[-3:],curve.Radius)
        return ("edge", *edge.GetPoint(True)[-3:], *edge.GetPoint(False)[-3:])
    return [describe(item) for item in refs]


def validate(doc, which, offset=130., *, moved=False):
    sketches = cast(doc.TopPart,"IModelContainer").Sketchs
    if which=="inclined" and sketches.Count==1:
        return
    sketch = sketches.Sketch(0 if which in ASSEMBLY else 1)
    refs = [o for o in array(cast(sketch,"IModelObject1").Links) if o.ModelObjectType==7]
    if which=="fault":
        sources = edge_report(refs)
        print("fault sources", "after motion" if moved else "after reopen", sources)
        target_edges = ([(30.,20.,4.), (75.,20.5,5.), (76.,54.,6.), (33.,54.5,7.)] if moved
                        else [(26.,18.,4.), (70.,18.,5.), (70.,51.,6.), (26.,51.,7.)])
        require(sorted(sources)==sorted(("circle",x,y,10.,r) for x,y,r in target_edges),
                "exactly four live circular sources after rollback and retry")
    with edit(sketch) as drawing:
        items = [o for o in objects(drawing) if o.DrawingObjectType!=89]
        if which=="inclined":
            require(not items and not refs, "inclined circle rejected")
            return
        if which=="foreign":
            require(len(items)==1 and items[0].DrawingObjectType==5 and xy(items[0])==(26.,18.)
                    and not constraints(items[0]) and not refs,"untouched foreign object")
            return
        if which=="ambiguous":
            require(len(items)==2 and len(refs)==1 and all(q.DrawingObjectType==2 and
                    not constraints(q) and cast(q,"IDrawingObject1").Style==1 for q in items),
                    "neither equally plausible circle modified")
            return
        targets = sorted((x,y) for x,y,_ in target_edges) if which=="fault" else sorted(expected(which,offset=offset))
        if moved and which in SIDE:
            targets=[(-28.,0.),(4.,38.),(10.,-37.)]
        points = [q for q in items if q.DrawingObjectType == 5 and snapped(q)]
        supports = [q for q in items if q.DrawingObjectType in (2,78) and snapped(q)]
        styles = sorted(cast(o,"IDrawingObject1").Style for o in supports)
        print("reopened",which,"links",len(refs),"centers",len(points),
              "supports",len(supports),"locations",sorted(xy(o) for o in points)[:4])
        require(sorted(xy(o) for o in points) == targets,"precise target coordinates")
        if which=="side-prior":
            lines=[o for o in items if o.DrawingObjectType==1]
            require(len(lines)==4 and all(cast(o,"IDrawingObject1").Style==1 for o in lines)
                    and len(refs)==7 and len(items)==10 and styles==[1,1,1],
                    "preserve the prior four segments and three normal circles")
            return
        if len(refs)!=len(targets):
            print("edge refs after reopen",edge_report(refs))
        require(len(refs) == len(targets),"source edge count")
        expected_styles = [6]*len(targets)
        if which in ("reuse","mixed","sequence","fault"):
            expected_styles[0] = 1
        require(styles == expected_styles,"construction styles or reused projection")
        require(len(items)==2*len(targets)+(3 if which in ("existing","fault") else 0),"no extra native objects")
        if which in ("existing","fault"):
            seg, = [cast(o,"ILineSegment") for o in items if o.DrawingObjectType==1]
            require(abs(seg.X2-seg.X1-32.)<1e-7 and seg.Style==1 and
                    any(q.ConstraintType==3 and q.Valid for q in constraints(seg)),"user segment")
            pt, = [o for o in items if o.DrawingObjectType == 5 and not snapped(o)]
            circle, = [cast(o,"ICircle") for o in items if o.DrawingObjectType==2 and not snapped(o)]
            require(xy(pt)==(70.,51.) and circle.Style==1 and
                    (circle.Xc,circle.Yc,circle.Radius)==(26.,18.,4.),"user geometry")


def verify(app, path, which):
    with hidden(app,path) as doc:
        validate(doc,which,{"overlap":0.,"rotated":200.}.get(which,130.))
        if which=="fault":
            move_sources(doc)
            validate(doc,which,moved=True)
        if which in ("side-edge","side-face","side-prior"):
            profile=cast(doc.TopPart,"IModelContainer").Sketchs.Sketch(0)
            with edit(profile) as draw:
                hole,=[c for c in (cast(obj,"ICircle") for obj in array(draw.Objects(2)))
                       if abs(c.Radius-7.)<1.e-7]
                hole.Xc=28.
                require(hole.Update(),"move one source in the side profile")
            doc.RebuildDocument()
            validate(doc,which,moved=True)
        if which in ASSEMBLY:
            part = doc.TopPart.Parts.Part(1)
            dest = 220. if which=="rotated" else 150.
            require(part.Placement.SetOrigin(dest,0.,0.), "new origin")
            part.UpdatePlacement(True)
            part.Update()
            doc.RebuildDocument()
            print("moved origin",part.Placement.GetOrigin())
            validate(doc,which,dest)


def run(app, sdk, mode, which):
    folder = workdir("native-")
    path = (make_side(app,folder) if which in SIDE else
            copy_fixture(MODELS["grid" if which=="grid-edges" else which],folder,"Input"))
    binary = (TEST_DIR.parent / (mode + "-Probe") / "KptProbe.rtw").resolve(strict=True)
    control = TEST_DIR / "probe-input.txt"
    result = folder / "result.txt"
    print(which,folder,flush=True)
    require(not any(item.LibraryName=="KptProbe" for item in entries(app)), "no previous test registration")
    with hidden(app,path) as doc:
        if which in SIDE:
            place_side(doc,which)
        if which=="rotated":
            part = doc.TopPart.Parts.Part(1)
            placement = part.Placement
            require(placement.Rotate(0.,0.,0.,0.,0.,1.,90.),"rotate second instance")
            require(placement.SetOrigin(200.,0.,0.),"set origin")
            part.UpdatePlacement(True)
            part.Update()
            doc.RebuildDocument()
            coords = cast(doc.TopPart,"IPart7").TransformPoint(26.,18.,10.,part)
            print("transformed center",coords)
            require(abs(coords[1]-182.)<1e-7 and abs(coords[2]-26.)<1e-7, "90 degree transform")
        if which=="overlap":
            part = doc.TopPart.Parts.Part(1)
            require(part.Placement.SetOrigin(0.,0.,20.),"share XY coordinates")
            part.UpdatePlacement(True)
            part.Update()
            doc.RebuildDocument()
            require(part.Placement.GetOrigin()[1:] == (0.,0.,20.),"different elevations")
        with control.open("x",encoding="ascii") as writer:
            writer.write(folder.name+" "+which+"\n")
        try:
            token = sdk.ksAttachKompasLibrary(str(binary))
            if not token:
                print("SDK",app.KompasError.Code,app.KompasError.Description)
            require(token,"attach test RTW")
            try:
                start = monotonic()
                require(sdk.ksExecuteKompasLibraryCommand(token,1),"execute probe")
                record = result.read_text(encoding="utf-8")
                print(record.rstrip(),"duration",round(monotonic()-start,3),"s")
                require(record.endswith("PASS\n"),"probe outcome")
                if which=="grid-edges":
                    require("individual=240 repeated=240 face=unchanged" in record,
                            "240 individual edges and repeat selections")
            finally:
                require(sdk.ksDetachKompasLibrary(token),"detach test RTW")
                cleanup(app, "KptProbe", binary)
        finally:
            control.unlink()
        if which=="fault":
            target=cast(doc.TopPart,"IModelContainer").Sketchs.Sketch(1)
            print("edge refs after EndEdit",edge_report(
                [o for o in array(cast(target,"IModelObject1").Links) if o.ModelObjectType==7]))
        if which!="inclined":
            cast(doc,"IKompasDocument").Save()
    if which!="inclined":
        verify(app,path,which)
    if which=="plate":
        verify_saved(app,path)
    print("PASS",mode,which,flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description="Build using build.ps1 -Probe before running.")
    parser.add_argument("cases",nargs="*")
    parser.add_argument("--release", action="store_true")
    parser.add_argument("--failure", choices=["Style","SecondLink","Exception"])
    args = parser.parse_args()
    mode = "Release" if args.release else "Debug"
    if args.failure:
        if args.release or args.cases:
            parser.error("fault is a standalone Debug test")
        mode += "-"+args.failure
        args.cases=["fault"]
    app = connect()
    require(app.Documents.Count == 0 or only_qa_sketch(app),"vacant app or live.py fixture")
    sdk = automation(app)
    for which in args.cases or [k for k in MODELS if k!="fault"]:
        if which not in MODELS and which not in SIDE and which!="grid-edges":
            parser.error("Unknown test")
        run(app,sdk,mode,which)
