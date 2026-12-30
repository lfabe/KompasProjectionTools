"""Reopen a test output and drive a dependent circle without loading the RTW."""
from argparse import ArgumentParser
from pathlib import Path
from shutil import copy2

from model import TEST_DIR, MODELS, array, cast, connect, edit, require, test_part, workdir
from link_probe import constraints, move, objects, report


def snapped(obj):
    return any((c.ConstraintType, c.Index, c.PartnerIndex, c.Valid) == (11, 0, 0, True)
               for c in constraints(obj))


def xy(obj):
    p = cast(obj, "IPoint")
    return round(p.X, 7), round(p.Y, 7)


def check(doc, *, mixed=False, x=26., dependent=False):
    sketches = cast(doc.TopPart, "IModelContainer").Sketchs
    target = sketches.Sketch(1)
    refs = array(cast(target, "IModelObject1").Links)
    print("saved 3D links", [int(o.ModelObjectType) for o in refs])
    require(sum(int(o.ModelObjectType)==7 for o in refs)==4, "exactly four 3D edges")
    with edit(target) as draw:
        entries = objects(draw)
        points = [o for o in entries if o.DrawingObjectType == 5]
        curves = [o for o in entries if o.DrawingObjectType in (2, 78)]
        unexpected = [o.DrawingObjectType for o in entries if o.DrawingObjectType not in (2, 5, 78, 89)]
        styles = sorted(cast(o, "IDrawingObject1").Style for o in curves)
        locations = sorted(xy(q) for q in points)
        print("supports and dependent styles", styles, "centres", locations, "unexpected", unexpected)
        require(not unexpected, "no extra geometry")
        require(all(cast(o,"IDrawingObject1").Style==7 for o in points), "point styles")
        require(locations == sorted([(x,18.),(26.,51.),(70.,18.),(70.,51.)]), "four exact centres")
        expected = [1 if mixed else 6, 6, 6, 6]
        if dependent:
            expected.append(1)
        require(styles == sorted(expected), "styles")
        require(all(snapped(o) for o in curves + points), "valid constraints")
        if dependent:
            driven = [cast(c,"ICircle") for c in curves if c.DrawingObjectType == 2
                      and abs(cast(c,"ICircle").Radius-0.75) < 1e-7]
            require(len(driven)==1 and abs(driven[0].Xc-x)<1e-7 and abs(driven[0].Yc-18)<1e-7,
                    "dependent circle follows")
            print("dependent centre", driven[0].Xc, driven[0].Yc)


def add_dependent(doc):
    target = cast(doc.TopPart, "IModelContainer").Sketchs.Sketch(1)
    with edit(target) as draw:
        point = next(o for o in objects(draw) if o.DrawingObjectType==5 and xy(o)==(26.,18.))
        c = draw.Circles.Add()
        c.Xc, c.Yc, c.Radius, c.Style = 26.,18.,0.75,1
        require(c.Update(), "dependent circle")
        constraint = cast(c, "IDrawingObject1").NewConstraint()
        constraint.ConstraintType, constraint.Index = 11, 0
        constraint.Partner = point
        constraint.PartnerIndex = 0
        require(constraint.Create(), "link dependent circle")


def verify_saved(app, path, mixed=False):
    path = path.resolve(strict=True)
    if (not path.is_relative_to(TEST_DIR.resolve()) and path not in
            {(MODELS/name).resolve() for name in ("Mixed.m3d","Centers.m3d")}
            or path.suffix.lower() != ".m3d"):
        raise ValueError("Only a local test part is accepted")
    work = workdir("saved-")
    local = work / "Copy.m3d"
    dependent = work / "Dependent.m3d"
    copy2(path,local)
    with test_part(app,local,allow_qa=True) as doc:
        check(doc,mixed=mixed)
        add_dependent(doc)
        cast(doc,"IKompasDocument").SaveAs(str(dependent))
    with test_part(app,dependent,allow_qa=True) as doc:
        check(doc,mixed=mixed,dependent=True)
        for radius in (4.,4.5):
            move(doc,31.,radius)
            check(doc,mixed=mixed,x=31.,dependent=True)
    print("PASS", path.name)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("model", type=Path, nargs="?", help="fixture relative to out/fixtures")
    parser.add_argument("--mixed", action="store_true")
    args = parser.parse_args()
    app = connect()
    if args.model:
        verify_saved(app,TEST_DIR / args.model,args.mixed)
    else:
        verify_saved(app,MODELS / "Mixed.m3d",True)
        verify_saved(app,MODELS / "Centers.m3d")
