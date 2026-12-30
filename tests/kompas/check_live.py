"""Read a Plate result in the editor. Optional --finish exits that QA sketch."""
from argparse import ArgumentParser
from pathlib import Path
import re
from time import monotonic, sleep

from check_saved import xy
from inspect_live import context
from link_probe import constraints, objects
from model import array, cast, require

# Sketch coordinates and source radii in the shared Plate fixture.
HOLES = {(26., 18.): 4., (70., 18.): 5., (70., 51.): 6., (26., 51.): 7.}


def props(item):
    return cast(item, "IDrawingObject1")


def centered_on(point):
    result = []
    for rule in constraints(point):
        if (rule.ConstraintType,rule.Index,rule.PartnerIndex,rule.Valid)!=(11,0,0,True):
            continue
        for partner in array(rule.Partner):
            if partner and cast(partner,"IDrawingObject").DrawingObjectType in (2,78):
                result.append(props(partner).Id)
    require(len(result)==1, "exactly one coincidence with the center of a support")
    return result[0]


def verify(fixture, result):
    app, doc, sketch, drawing = context()
    path=Path(cast(doc,"IKompasDocument").PathName).resolve(strict=True)
    require(path.parent.name==fixture and path.name=="KptPlate.m3d","requested Plate copy")
    fragment = cast(app.ActiveDocument,"IKompasDocument2D1")
    require(fragment.EnableUndo and not fragment.UndoContainer,"idle history group")
    expected = {(26.,18.):4.} if result=="first" else HOLES
    expected_styles = {xy:6 for xy in expected}
    if result in ("first","mixed"):
        expected_styles[26.,18.]=1
    contents = [o for o in objects(drawing) if o.DrawingObjectType!=89]
    points = [o for o in contents if o.DrawingObjectType==5]
    curves = {props(o).Id:o for o in contents if o.DrawingObjectType in (2,78)}
    require(len(contents)==2*len(expected) and len(curves)==len(points)==len(expected),
            "matching support and point counts, no other primitives")
    require(sorted(xy(p) for p in points)==sorted(expected),"expected hole positions")
    sources = set()
    for ref in array(cast(sketch, "IModelObject1").Links):
        if not ref or not ref.Valid or ref.ModelObjectType!=7:
            continue
        edge = cast(ref, "IEdge")
        if not edge.IsPeriodic:
            continue
        model_curve = edge.MathCurve
        center = tuple(round(x,7) for x in model_curve.GetCentre()[-3:])
        sources.add((*center,round(model_curve.Radius,7)))
    # A live sketch may still contain stale edge references. Require positive
    # evidence for each actual center and check motion separately after saving.
    used = set()
    for point in sorted(points,key=xy):
        x,y=xy(point)
        support = centered_on(point)
        require(support in curves and support not in used,"unique support ID")
        used.add(support)
        circle = props(curves[support])
        require(props(point).Style==7 and circle.Style==expected_styles[x,y],"expected styles")
        require((x,y,10.,expected[x,y]) in sources, "3D reference at expected position and radius")
        print("center",x,y,"ID",props(point).Id,"support",support,"style",circle.Style)
    print("PASS",fixture,result,"points",len(used),"native selection",app.IsKompasCommandCheck(10107))
    return app,sketch


def finish(fixture, result):
    app,_ = verify(fixture,result)
    require(not any(app.IsKompasCommandCheck(c) for c in (10107,10223)),"no active selection")
    # v24 rejects ISketch.EndEdit on a sketch entered interactively. Only
    # toggle the checked native edit command on the validated visible copy.
    command=20116  # prCreateSketch
    require(app.IsKompasCommandCheck(command) and app.IsKompasCommandEnable(command),
            "active interactive sketch")
    require(app.ExecuteKompasCommand(command,True),"exit the verified test sketch")
    deadline = monotonic()+5.
    while app.Documents.Count==2 and monotonic()<deadline:
        sleep(.08)
    require(app.Documents.Count==1 and app.ActiveDocument.DocumentType==4,
            "test part after sketch edit")
    print("finished sketch",fixture)


if __name__=="__main__":
    parser=ArgumentParser()
    parser.add_argument("fixture",help="gui-* directory printed by live.py")
    parser.add_argument("result",choices=("first","mixed","centers"))
    parser.add_argument("--finish",action="store_true",help="exit the verified QA sketch without saving the file")
    args=parser.parse_args()
    if not re.fullmatch(r"gui-[a-z0-9_]+",args.fixture):
        parser.error("Expected a gui-* fixture ID")
    (finish if args.finish else verify)(args.fixture,args.result)
