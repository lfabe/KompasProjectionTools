"""Generate isolated KOMPAS v24 acceptance models in out/fixtures, using SDK 7."""
from argparse import ArgumentParser
from collections import Counter
from functools import partial
from math import isclose
from model import (array, cast, circular_edges, connect, copy_fixture, edit, extrude, model_objects,
                   new_sketch, require, save, test_part, workdir)

hidden_model = partial(test_part, allow_qa=True)


def line(drawing, start, end):
    seg = drawing.LineSegments.Add()
    seg.X1, seg.Y1 = start
    seg.X2, seg.Y2 = end
    seg.Style = 1
    require(seg.Update(), "profile segment")
    return seg


def arc(drawing, center, r, t1, t2):
    obj = drawing.Arcs.Add()
    obj.Xc, obj.Yc = center
    obj.Radius = r
    obj.Angle1, obj.Angle2 = t1,t2
    obj.Direction, obj.Style = False, 1
    require(obj.Update(), "circular arc")
    return obj


def circle(drawing, center, r):
    obj = drawing.Circles.Add()
    obj.Xc, obj.Yc = center
    obj.Radius, obj.Style = r, 1
    require(obj.Update(), "circle")


def profile(drawing):
    # A rounded outer boundary, a capsule-shaped slot, an ellipse and one hole.
    line(drawing,(8.,0.),(92.,0.))
    arc(drawing,(92.,8.),8.,270.,360.)
    line(drawing,(100.,8.),(100.,62.))
    arc(drawing,(92.,62.),8.,0.,90.)
    line(drawing,(92.,70.),(8.,70.))
    arc(drawing,(8.,62.),8.,90.,180.)
    line(drawing,(0.,62.),(0.,8.))
    arc(drawing,(8.,8.),8.,180.,270.)
    line(drawing,(48.,15.),(78.,15.))
    arc(drawing,(78.,22.),7.,-90.,90.)
    line(drawing,(78.,29.),(48.,29.))
    arc(drawing,(48.,22.),7.,90.,270.)
    circle(drawing,(22.,22.),6.)
    ellipse = drawing.Ellipses.Add()
    ellipse.Xc, ellipse.Yc = 65.,50.
    ellipse.SemiAxisA, ellipse.SemiAxisB = 18.,8.
    ellipse.Style, ellipse.Angle = 1,0.
    require(ellipse.Update(), "ellipse")


def slotted(app, folder):
    with hidden_model(app) as doc:
        source = new_sketch(doc)
        with edit(source) as drawing:
            profile(drawing)
        body = extrude(doc,source)
        kinds = Counter()
        for q in model_objects(body,7):
            edge = cast(q,"IEdge")
            if edge.IsPeriodic and edge.IsCircle:
                kinds["circle"] += 1
            elif edge.IsArc:
                kinds["arc"] += 1
            elif edge.IsEllipse:
                kinds["ellipse"] += 1
        print("curves",kinds)
        require(kinds["circle"] == 2 and kinds["arc"] >= 12 and kinds["ellipse"] >= 2,
                "slot and rounded corners with exactly one hole")
        return save(doc,"Slot",folder)


def populated(app, folder):
    plate = copy_fixture("Plate.m3d",folder)
    with hidden_model(app,plate) as doc:
        sketch = new_sketch(doc)
        with edit(sketch) as drawing:
            seg = line(drawing,(28.,89.),(60.,89.))
            horizontal = cast(seg,"IDrawingObject1").NewConstraint()
            horizontal.ConstraintType = 3
            require(horizontal.Create(),"horizontal QA segment")
            circle(drawing,(26.,18.),4.)  # deliberately coincident but NOT projected
            pt = drawing.Points.Add()
            pt.X,pt.Y,pt.Style = 70.,51.,7
            require(pt.Update(),"unrelated point in a hole center")
        return save(doc,"Existing",folder)


def inclined(app, folder):
    with hidden_model(app) as doc:
        part = doc.TopPart
        planes = cast(part,"IAuxiliaryGeomContainer").Planes3D
        plane = cast(planes.Add(15), "IPlane3DByAngle")
        plane.BasePlane = part.DefaultObject(1)
        plane.BaseLine = part.DefaultObject(71)
        plane.Angle,plane.Direction = 30.,True
        require(plane.Update(), "plane at 30 degrees")
        sketch = new_sketch(doc,plane)
        with edit(sketch) as drawing:
            circle(drawing,(35.,30.),14.)
        ext = extrude(doc,sketch)
        require(len(list(circular_edges(ext)))==2,"inclined cylinder")
        return save(doc,"Inclined",folder)


def assembly(app, folder):
    plate = copy_fixture("Plate.m3d",folder)
    with hidden_model(app,assembly=True) as doc:
        top = cast(doc.TopPart,"IPart7")
        parts = top.Parts
        for dx in (0.,130.):
            instance = parts.AddFromFile(str(plate),True,False)
            require(instance is not None,"insert plate")
            if instance.Fixed:
                instance.Fixed = False
                require(instance.Update(),"release fixed component")
            p = instance.Placement
            require(p.SetOrigin(dx,0.,0.),"set origin")
            placed = instance.UpdatePlacement(True)
            updated = instance.Update()
            origin = instance.Placement.GetOrigin()
            print("assembly",dx,"placed", placed,updated,"origin",origin)
            require(isclose(origin[1],dx),"place instance")
        require(parts.Count == 2,"two instances")
        doc.RebuildDocument()
        saved = save(doc,"Pair",folder)
    with hidden_model(app,saved) as doc:
        check_assembly(doc)
    return saved


def check_assembly(doc):
    top = cast(doc.TopPart,"IPart7")
    id_api = cast(doc,"IKompasDocument1")
    ids, edge_ids = set(), set()
    require(top.Parts.Count == 2,"reopened assembly")
    for i in range(2):
        p = top.Parts.Part(i)
        key = id_api.GetObjectId(p,None)
        ids.add(key)
        ext = cast(p,"IModelContainer").Extrusions.Extrusion(0)
        hole = next(e for e,xyz,r in circular_edges(ext) if isclose(r,4.) and xyz[2]>9.)
        edge_ids.add(id_api.GetObjectId(hole,None))
        print("instance",i,"origin",p.Placement.GetOrigin(),
              "edge coords",hole.MathCurve.GetCentre(),"transformed",top.TransformPoint(26.,18.,10.,p))
    require(len(ids) == 2 and all(ids), "component identities")
    print("distinct edge IDs",len(edge_ids))


def many(app,folder):
    with hidden_model(app) as doc:
        sketch = new_sketch(doc)
        with edit(sketch) as drawing:
            corners = [(0.,0.),(200.,0.),(200.,120.),(0.,120.)]
            for a,b in zip(corners,corners[1:]+corners[:1]):
                line(drawing,a,b)
            for x in range(5,200,10):
                for y in range(5,120,10):
                    circle(drawing,(float(x),float(y)),2.)
        body = extrude(doc,sketch)
        require(len(list(circular_edges(body)))==480,"240 through holes")
        return save(doc,"Grid",folder)


if __name__ == "__main__":
    cases = {"slot":slotted,"existing":populated,"inclined":inclined,"pair":assembly,"grid":many}
    parser = ArgumentParser()
    parser.add_argument("models",nargs="*",help=", ".join(cases))
    opts = parser.parse_args()
    app = connect()
    for name in opts.models or cases:
        if name not in cases:
            parser.error("Unknown fixture " + name)
        folder = workdir(name+"-")
        print("saved",cases[name](app,folder))
