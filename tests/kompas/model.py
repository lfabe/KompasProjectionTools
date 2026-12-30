"""KOMPAS v24 integration fixture. Operate only on a new part in a vacant session."""
from contextlib import contextmanager
from functools import lru_cache
from shutil import copy2
from tempfile import mkdtemp
import os
from pathlib import Path

import pythoncom as com
from win32com.client import dynamic

BIN = Path(os.environ["ProgramFiles"]) / "ASCON/KOMPAS-3D v24/Bin"
TYPELIB = com.LoadTypeLib(str(BIN / "kAPI7.tlb"))
TYPES = {TYPELIB.GetDocumentation(i)[0]: i for i in range(TYPELIB.GetTypeInfoCount())}
TEST_DIR = Path(__file__).resolve().parents[2] / "out" / "fixtures"
MODELS = Path(__file__).resolve().parents[1] / "models"


def workdir(prefix):
    TEST_DIR.mkdir(exist_ok=True, parents=True)
    return Path(mkdtemp(prefix=prefix,dir=TEST_DIR))


def copy_fixture(name, target, stem=None):
    source = (MODELS / name).resolve(strict=True)
    if (source.parent != MODELS.resolve() or source.suffix.lower() not in (".m3d",".a3d")
            or not target.resolve().is_relative_to(TEST_DIR.resolve())):
        raise ValueError("Only packaged QA models can be used")
    path = target / ((stem or source.stem) + source.suffix)
    if path.exists():
        raise FileExistsError(path)
    if source.suffix.lower() == ".a3d":
        copy_fixture("Plate.m3d",target)
    return Path(copy2(source,path))


@lru_cache(maxsize=None)
def info(name):
    return TYPELIB.GetTypeInfo(TYPES[name])


def cast(obj, name):
    if obj is None:
        raise ValueError(f"No object for {name}")
    t = info(name)
    ptr = getattr(obj, "_oleobj_", obj).QueryInterface(t.GetTypeAttr().iid, com.IID_IDispatch)
    return dynamic.Dispatch(ptr, userName=name, typeinfo=t)


def array(obj):
    if obj is None:
        return []
    return obj if isinstance(obj, (tuple, list)) else [obj]


def connect():
    app = cast(com.GetActiveObject("KOMPAS.Application.7"), "IApplication")
    if "v24" not in app.ApplicationName(True):
        raise RuntimeError("Requires KOMPAS-3D v24")
    return app


def only_qa_sketch(app):
    """A detached live.py session can coexist with hidden model-generation jobs."""
    if app.Documents.Count != 2 or not app.ActiveDocument:
        return False
    if any(app.IsKompasCommandCheck(i) for i in (10107,10223)):
        return False
    sketch, model = app.Documents.Item(0),app.Documents.Item(1)
    if sketch.DocumentType != 2 or model.DocumentType != 4:
        return False
    path = Path(model.PathName).resolve(strict=True)
    return (path.parent.parent == TEST_DIR.resolve() and path.parent.name.startswith("gui-")
            and path.name == "KptPlate.m3d" and cast(sketch, "IFragmentDocument").IsSketch
            and cast(model, "IKompasDocument3D1").EditObject is not None)


@contextmanager
def test_part(app, source=None, visible=False, *, assembly=False, allow_qa=False):
    docs = app.Documents
    previous = None
    if docs.Count != 0 and allow_qa and not visible and only_qa_sketch(app):
        previous = docs.Item(0)
    elif docs.Count != 0:
        raise RuntimeError("Use a vacant KOMPAS session before starting this test")
    if source:
        source = source.resolve(strict=True)
        if not source.is_relative_to(TEST_DIR.resolve()):
            raise ValueError("This test accepts only its own fixtures")
        doc = docs.Open(str(source), visible, False)
    else:
        doc = docs.AddWithDefaultSettings(5 if assembly else 4, visible)
    require(doc is not None, "open test model")
    try:
        if previous:
            # In v24 even an invisible document can temporarily be ActiveDocument.
            require(not doc.Visible and doc._oleobj_ != previous._oleobj_ and
                    doc.DocumentType in (4,5), "hidden document isolation")
        yield cast(doc, "IKompasDocument3D")
    finally:
        require(doc.Close(0), "close own hidden file")  # kdDoNotSaveChanges
        if previous:
            # After SaveAs, ActiveDocument can be the owning part. The original
            # sketch fragment must still be open and have the same identity.
            require(only_qa_sketch(app) and previous._oleobj_ == app.Documents.Item(0)._oleobj_,
                    "same scratch sketch")


@contextmanager
def edit(sketch):
    fragment = sketch.BeginEdit()
    if fragment is None:
        raise RuntimeError("Cannot edit test sketch")
    try:
        view = cast(fragment, "IKompasDocument2D").ViewsAndLayersManager.Views.ActiveView
        yield cast(view, "IDrawingContainer")
    finally:
        if not sketch.EndEdit():
            raise RuntimeError("Cannot finish test sketch")


def require(ok, action):
    if not ok:
        raise RuntimeError(f"KOMPAS declined {action}")


def new_sketch(doc, plane=None):
    part = doc.TopPart
    sketch = cast(part, "IModelContainer").Sketchs.Add()
    sketch.Plane = plane if plane is not None else cast(part, "IPart7").DefaultObject(1)
    require(sketch.Update(), "sketch creation")
    return sketch


def base_plate(doc):
    sketch = new_sketch(doc)
    with edit(sketch) as drawing:
        corners = [(0., 0.), (100., 0.), (100., 70.), (0., 70.)]
        for start, end in zip(corners, corners[1:] + corners[:1]):
            line = drawing.LineSegments.Add()
            line.X1, line.Y1 = start
            line.X2, line.Y2 = end
            line.Style = 1
            require(line.Update(), "line")
        for x, y, r in [(26., 18., 4.), (70., 18., 5.), (70., 51., 6.), (26., 51., 7.)]:
            circle = drawing.Circles.Add()
            circle.Xc, circle.Yc, circle.Radius = x, y, r
            circle.Style = 1
            require(circle.Update(), "circle")
        print("base sketch", [(cast(o, "ICircle").Xc, cast(o, "ICircle").Yc,
                               cast(o, "ICircle").Radius, cast(o, "ICircle").Style)
                              for o in array(drawing.Objects(2))])
    print("profile edges", [(q,len(array(sketch.Edges(q)))) for q in (1,2)])
    return sketch, extrude(doc,sketch)


def extrude(doc, sketch):
    ext = cast(doc.TopPart, "IModelContainer").Extrusions.Add(24)  # o3d_baseExtrusion
    ext.Sketch = sketch
    ext.Direction = 0
    require(ext.SetSideParameters(True, 0, 10., 0., False, None), "extrusion depth")
    require(ext.Update(), "extrusion")
    return ext


def model_objects(feature, kind):
    return list(array(cast(feature, "IFeature7").ModelObjects(kind)))


def circular_edges(ext):
    for obj in model_objects(ext, 7):
        edge = cast(obj, "IEdge")
        if edge.IsPeriodic:
            curve = edge.MathCurve
            yield edge, tuple(curve.GetCentre())[-3:], curve.Radius


def save(doc, stem, folder=TEST_DIR):
    TEST_DIR.mkdir(parents=True, exist_ok=True)
    extension = ".a3d" if cast(doc, "IKompasDocument").DocumentType == 5 else ".m3d"
    path = folder / (stem + extension)
    require(path.resolve().is_relative_to(TEST_DIR.resolve()),"fixture output")
    if path.exists():
        raise FileExistsError(path)
    cast(doc, "IKompasDocument").SaveAs(str(path))
    if not path.exists():
        raise RuntimeError(f"Did not save {path}")
    return path


if __name__ == "__main__":
    app = connect()
    print(app.ApplicationName(True), "open documents", app.Documents.Count)
    with test_part(app) as doc:
        sketch, extrusion = base_plate(doc)
        print("objects", [(i, len(model_objects(extrusion, i)))
                          for i in [6, 7, 8, 13, 70]])
        circles = list(circular_edges(extrusion))
        print("circular edges", [(pos, radius) for _, pos, radius in circles])
        require(len(circles) == 8, "four complete holes")
        print("saved", save(doc, "Plate",workdir("base-")))
