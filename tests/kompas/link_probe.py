"""Exercise native sketch dependencies on a disposable part. Never runs the plugin."""
from math import isclose
from model import array, cast, circular_edges, connect, copy_fixture, edit, new_sketch, require, test_part, workdir


def objects(drawing):
    return [cast(obj, "IDrawingObject") for obj in array(drawing.Objects(0))]


def feature(sketch):
    return cast(sketch, "IFeature7")


def constraints(obj):
    return [cast(q, "IParametriticConstraint")
            for q in array(cast(obj, "IDrawingObject1").Constraints)]


def curve_states(drawing):
    # In the v24 headers ksObjectWrongProjection is 4. The state exposed by
    # a silent BeginEdit(false) need not match that of a visible sketch.
    return [(props.Id, props.ConstraintsState)
            for obj in objects(drawing) if obj.DrawingObjectType in (1, 2, 78)
            for props in (cast(obj, "IDrawingObject1"),)]


def report(drawing, title):
    summary = []
    for item in objects(drawing):
        props = cast(item, "IDrawingObject1")
        record = [item.DrawingObjectType, props.Style, props.Id]
        if item.DrawingObjectType == 78:
            curve = props.GetCurve2D()
            record.append((curve.CurveType, curve.BaseCurveType, curve.IsClosed))
        if item.DrawingObjectType == 5:
            p = cast(item, "IPoint")
            record.append((p.X, p.Y))
        record.append([(q.ConstraintType, q.Index, q.PartnerIndex, q.Valid)
                       for q in constraints(item)])
        summary.append(record)
    print(title, summary)


def create_center(drawing, projection):
    point = drawing.Points.Add()
    point.X, point.Y = 26., 18.
    point.Style = 7
    require(point.Update(), "creating test point")
    constraint = cast(point, "IDrawingObject1").NewConstraint()
    constraint.ConstraintType = 11  # ksCMergePoints
    constraint.Index = 0
    constraint.Partner = projection
    constraint.PartnerIndex = 0
    require(constraint.Create(), "connecting centre")
    return point


def source(doc):
    model = cast(doc.TopPart, "IModelContainer")
    return next(e for e, xyz, r in circular_edges(model.Extrusions.Extrusion(0))
                if isclose(r, 4.) and isclose(xyz[2], 10.))


def build(doc, remove):
    edge = source(doc)
    target = new_sketch(doc)
    with edit(target) as drawing:
        print("project", target.GetPointProjectionToXY(26., 18., 10.))
        projection, = array(target.AddProjectionOf(edge))
        report(drawing, "native")
        print("repeat", len(array(target.AddProjectionOf(edge))))
        report(drawing, "after repeat")
        projection = cast(projection, "IDrawingObject")
        cast(projection, "IDrawingObject1").Style = 6
        require(projection.Update(), "construction style")
        create_center(drawing, projection)
        report(drawing, "linked")
        if remove:
            print("delete support", projection.Delete())
            report(drawing, "without support")
    print("links", [(q.ModelObjectType, q.Name) for q in array(cast(target, "IModelObject1").Links)])
    return target


def move(doc, x, radius):
    sketches = cast(doc.TopPart, "IModelContainer").Sketchs
    with edit(sketches.Sketch(0)) as draw:
        circles = [cast(q, "ICircle") for q in array(draw.Objects(2))]
        circle = next(q for q in circles if isclose(q.Yc, 18.) and q.Xc < 50.)
        circle.Xc, circle.Radius = x, radius
        require(circle.Update(), "moving source")
    print("rebuild", doc.RebuildDocument())
    with edit(sketches.Sketch(1)) as draw:
        report(draw, "after rebuild")
        return [(cast(q,"IPoint").X,cast(q,"IPoint").Y) for q in array(draw.Objects(5))]


def run():
    app = connect()
    print(app.ApplicationName(True), "documents", app.Documents.Count)
    work = workdir("link-")
    plate = copy_fixture("Plate.m3d",work)
    for remove in (True, False):
        path = work / ("Detached.m3d" if remove else "Linked.m3d")
        with test_part(app, plate, allow_qa=True) as doc:
            build(doc, remove)
            cast(doc, "IKompasDocument").SaveAs(str(path))
        with test_part(app, path, allow_qa=True) as doc:
            result = move(doc, 31., 4.)
            resized = move(doc, 31., 4.5)
            print("support removed", remove, "center followed", result == [(31., 18.)])
            expected = [(26., 18.)] if remove else [(31., 18.)]
            require(result == resized == expected, "center dependence control")
    print("models", work)


if __name__ == "__main__":
    run()
