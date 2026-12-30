"""Follow each source independently on an isolated GUI result, without our RTW."""
from argparse import ArgumentParser
from shutil import copy2
from pathlib import Path

from catalog import entries
from check_saved import xy
from link_probe import curve_states, objects, report
from model import TEST_DIR, MODELS, array, cast, connect, edit, require, test_part, workdir


def sketch_state(target, title, native=False):
    links = array(cast(target, "IModelObject1").Links)
    print(title, "valid links", [o.ModelObjectType for o in links if o.Valid])
    with edit(target) as draw:
        report(draw, title)
        print(title,"curve states",curve_states(draw))
        if native:
            return sorted((round(c.Xc,7),round(c.Yc,7)) for c in
                          (cast(q,"ICircle") for q in array(draw.Objects(2))))
        return sorted(xy(o) for o in objects(draw) if o.DrawingObjectType == 5)


def move_sources(doc):
    sketches = cast(doc.TopPart,"IModelContainer").Sketchs
    expected = {}
    with edit(sketches.Sketch(0)) as draw:
        for item in array(draw.Objects(2)):
            circle = cast(item,"ICircle")
            x, y, radius = circle.Xc, circle.Yc, circle.Radius
            circle.Xc, circle.Yc = x+radius, y+radius/2
            expected[round(x,7),round(y,7)] = round(x+radius,7), round(y+radius/2,7)
            require(circle.Update(),"move QA hole")
    doc.RebuildDocument()
    cast(doc,"IKompasDocument3D1").CompleteRebuildDocument()
    return expected


def follow_all(app, path, *, native=False):
    require(not any(e.LibraryName in ("KptProbe","KptProjection") for e in entries(app)),
            "unloaded test modules")
    path = path.resolve(strict=True)
    require((path.parent.parent == TEST_DIR.resolve() and path.parent.name.startswith("gui-")
             and path.name == "KptPlate.m3d") or
            (path.parent == MODELS.resolve() and path.name in ("Centers.m3d","Mixed.m3d")),
            "QA part with centers")
    folder = workdir("motion-")
    copy = Path(copy2(path,folder/"Copy.m3d"))
    with test_part(app,copy,allow_qa=True) as doc:
        sketches = cast(doc.TopPart,"IModelContainer").Sketchs
        target = sketches.Sketch(1)
        print("source",path.parent.name,path.name)
        before = sketch_state(target,"before",native)
        expected = move_sources(doc)
        after = sketch_state(target,"after",native)
        require(len(expected)==4 and set(before)==set(expected), "four initial hole positions")
        if not native:
            require(len(before)==4,"no duplicate points")
        wanted = sorted(expected[p] for p in before)
        print("positions",before,"->",after,"expected",wanted)
        require(after==wanted, "four independently moving centers")
        print("PASS",path.name)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("fixture",nargs="?")
    parser.add_argument("--native",action="store_true",help="inspect a pure native projection for comparison")
    args = parser.parse_args()
    app = connect()
    if args.fixture:
        follow_all(app, TEST_DIR / args.fixture / "KptPlate.m3d",native=args.native)
    else:
        for name in ("Centers.m3d","Mixed.m3d"):
            follow_all(app, MODELS / name)
