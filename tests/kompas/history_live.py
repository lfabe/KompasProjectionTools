"""Check native document history on an isolated live.py sketch via SDK 7."""
from argparse import ArgumentParser
from pathlib import Path
from time import sleep, monotonic
import re

from cycles import fingerprint
from inspect_live import context
from model import cast, array, require


def state():
    app, model, sketch, drawing = context()
    path = Path(cast(model,"IKompasDocument").PathName).resolve()
    require(path.name=="KptPlate.m3d","a disposable part from live.py")
    parent = cast(model,"IKompasDocument3D")
    frag = cast(app.ActiveDocument,"IKompasDocument2D1")
    flags = tuple(int(v) for v in (frag.EnableUndo,frag.UndoContainer,parent.EnableUndo,parent.UndoContainer))
    require(flags[:2]==(1,0),"enabled idle 2D history")
    links = array(cast(sketch,"IModelObject1").Links)
    edges = sorted(tuple(round(x,6) for x in cast(o,"IEdge").MathCurve.GetCentre()[-3:])
                   for o in links if o.Valid and o.ModelObjectType==7 and cast(o,"IEdge").IsPeriodic)
    return (path.parent.name,flags,app.IsKompasCommandCheck(10107),fingerprint(drawing),edges)


def show(label, record):
    name,flags,native,data,edges=record
    print(label, name, "undo & group (2D, 3D)",flags,"native",native,"objects excluding origin",
          [(t,s,i) for i,t,s,_ in data if t!=89],"circular links",edges)


def test(steps, expected=None, fixture=None):
    before = last = state()
    show("start",before)
    if fixture:
        require(fixture==before[0],"requested temporary copy is active")
    if not steps:
        app,model,_,_ = context()
        print("changed (model, sketch)",model.Changed,app.ActiveDocument.Changed,
              "available (undo, redo)",app.IsKompasCommandEnable(10211),app.IsKompasCommandEnable(10212))
    for step in steps:
        app, model, _, _ = context()
        cmd = {"z":10211,"y":10212,"e":10107}[step]
        require(Path(cast(model,"IKompasDocument").PathName).resolve().parent.name==fixture==before[0],
                "requested temporary copy remains active")
        require(not app.IsKompasCommandCheck(10223),"not in intersection mode")
        require(bool(app.IsKompasCommandCheck(cmd)) if step=="e" else app.IsKompasCommandEnable(cmd),
                "available history action "+step)
        require(app.ExecuteKompasCommand(cmd, True),"native history operation")
        deadline = monotonic()+3.
        while monotonic()<deadline:
            sleep(.08)
            now = state()
            require(now[0]==before[0],"same QA file")
            if (step=="e" and not now[2]) or (step!="e" and now[3]!=last[3]):
                break
        else:
            raise AssertionError("No change for "+step)
        show(step,now)
        last = now
    if expected is not None:
        require(len(last[4])==expected,"expected number of linked circles")
    if steps and steps.count("z")==steps.count("y"):
        require(last[3]==before[3],"same restored objects, styles and constraints")
        require(last[4]==before[4],"same restored circular edge links")
        print("PASS round trip")


if __name__=="__main__":
    parser = ArgumentParser()
    parser.add_argument("fixture",nargs="?")
    parser.add_argument("actions",nargs="?",default="")
    parser.add_argument("--circles",type=int)
    args = parser.parse_args()
    if args.actions and (not re.fullmatch("gui-[a-z0-9_]+",args.fixture or "")
                         or not re.fullmatch("[zye]{1,10}",args.actions) or args.actions.count("e")>1):
        parser.error("Supply gui-* directory and at most ten native history actions, e.g. zey")
    test(args.actions,args.circles,args.fixture)
