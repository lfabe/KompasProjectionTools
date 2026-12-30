"""Inspect only a disposable fixture being edited by the interactive QA harness."""
from argparse import ArgumentParser
from pathlib import Path
from model import TEST_DIR, cast, connect, array, require
from link_probe import curve_states, report, source


def context():
    app = connect()
    require(app.Documents.Count == 2 and app.ActiveDocument.DocumentType == 2, "test sketch")
    doc = app.Documents.Item(1)
    path = Path(doc.PathName).resolve(strict=True)
    require(path.parent.parent == TEST_DIR.resolve() and path.parent.name.startswith("gui-")
            and path.name in ("KptPlate.m3d","KptPlate.a3d")
            and doc.DocumentType in (4,5), "isolated test file")
    sketch = cast(cast(doc, "IKompasDocument3D1").EditObject, "ISketch")
    v = cast(app.ActiveDocument, "IKompasDocument2D").ViewsAndLayersManager.Views.ActiveView
    return app, cast(doc,"IKompasDocument3D"), sketch, cast(v, "IDrawingContainer")


def main():
    args = ArgumentParser()
    args.add_argument("--documents", action="store_true")
    args.add_argument("--test-projection", action="store_true")
    args.add_argument("--links", action="store_true")
    args.add_argument("--length", type=int, choices=(32,36), help="set the QA line above the plate")
    args.add_argument("--panel", action="store_true")
    args.add_argument("--context", action="store_true")
    args.add_argument("--try-begin", action="store_true")
    options = args.parse_args()
    if options.documents:
        app = connect()
        for i in range(app.Documents.Count):
            d = app.Documents.Item(i)
            path = Path(d.PathName).resolve() if d.PathName else None
            own = path and path.is_relative_to(TEST_DIR.resolve())
            print(i, d.DocumentType, path.relative_to(TEST_DIR.resolve()) if own else "-",
                  "visible", d.Visible, "active", d._oleobj_ == app.ActiveDocument._oleobj_)
        return
    app, doc, sketch, drawing = context()
    print("native (projection, intersection, bar)", [app.IsKompasCommandCheck(i) for i in [10107, 10223, 46541]])
    history = cast(app.ActiveDocument,"IKompasDocument2D1")
    print("history (recording, container, undo, redo)", history.EnableUndo, history.UndoContainer,
          app.IsKompasCommandEnable(10211), app.IsKompasCommandEnable(10212))
    report(drawing, "before")
    print("plane", sketch.GetPoint3D(26., 18.), sketch.GetPointProjectionToXY(26., 18., 10.))
    if options.context:
        key = cast(doc,"IKompasDocument1").GetObjectId(sketch,None)
        print("key length",len(key), "after id", sketch.GetPoint3D(26.,18.))
        fresh = cast(cast(doc, "IKompasDocument3D1").EditObject, "ISketch")
        print("new edit", fresh.GetPoint3D(26.,18.))
    if options.length:
        require(not any(app.IsKompasCommandCheck(i) for i in [10107,10223]), "no native projection")
        line, = [cast(o,"ILineSegment") for o in array(drawing.Objects(1))
                 if cast(o,"ILineSegment").Y1 > 75 and cast(o,"ILineSegment").Y2 > 75]
        props = cast(line, "IDrawingObject1")
        oid = props.Id
        require(abs(line.Y1-line.Y2) < 1e-6 and 25 < line.X2-line.X1 < 40, "horizontal QA line")
        line.X2 = line.X1 + options.length
        require(line.Update(), "editing QA line")
        require(props.Id == oid and abs(line.X2-line.X1-options.length)<1e-6, "same segment, new length")
        print("edited", oid, line.X2-line.X1)
        report(drawing, "after")
    if options.panel:
        for own in (False, True):
            mgr = app.CreatePropertyManager(own)
            if mgr:
                tabs = mgr.PropertyTabs
                std = tabs.SystemTab
                print("own", own, mgr.Caption, mgr.Label, mgr.SpecToolbar, mgr.Active, tabs.Count)
                if std:
                    controls = std.PropertyControls
                    print("system tab", std.Caption, controls.Count)
                    for i in range(min(8,controls.Count)):
                        control = controls.Item(i)
                        print(i,control.ControlType,control.Id,control.Name)
    if options.links:
        print("curve states",curve_states(drawing))
        for obj in array(cast(sketch, "IModelObject1").Links):
            print("link", obj.ModelObjectType, obj.Name)
        for obj in array(drawing.Objects(2)):
            source3d = cast(doc,"IKompasDocument3D1").FindObjectByAssociationGeometry(obj)
            print("circle", cast(obj, "IDrawingObject1").Id, "source",
                  source3d and source3d.ModelObjectType)
    if options.try_begin:
        active = app.ActiveDocument
        fragment = sketch.BeginEdit()
        print("begun", bool(fragment), "docs", app.Documents.Count, "same",
              fragment and cast(fragment, "IKompasDocument")._oleobj_ == active._oleobj_)
        if not fragment:
            return
        try:
            print("plane", sketch.GetPoint3D(26., 18.))
            proj = array(sketch.AddProjectionOf(source(doc)))
            print("projection",len(proj))
            report(drawing, "in scope")
        finally:
            print("end",sketch.EndEdit(),"docs",app.Documents.Count)
        return
    if options.test_projection:
        obj = source(doc)
        print("source", obj.MathCurve.GetCentre())
        proj = array(sketch.AddProjectionOf(obj))
        print("result", len(proj))
        print("error", app.KompasError.Code, app.KompasError.Description)
        report(drawing, "after")
        print("plane", sketch.GetPoint3D(26., 18.), sketch.GetPointProjectionToXY(26., 18., 10.))


if __name__ == "__main__":
    main()
