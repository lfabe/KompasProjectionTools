"""Check source loss on disposable files, after unloading every QA library."""
from catalog import entries
from check_saved import check, xy
from link_probe import curve_states, objects
from model import array, cast, connect, copy_fixture, edit, require, test_part, workdir


def edge_count(target):
    links = array(cast(target,"IModelObject1").Links)
    return sum(1 for o in links if o and o.ModelObjectType==7 and o.Valid)


def inspect(target, expected):
    feature = cast(target,"IFeature7")
    print("loss diagnostic", "ObjectError",feature.ObjectError,"State",feature.State,
          "remaining edge links",edge_count(target))
    require(edge_count(target)==3,"three unbroken references")
    with edit(target) as drawing:
        states = curve_states(drawing)
        print("curve states after source loss",states)
        require(len(states)==4 and sum(state==4 for _,state in states)==1,
                "exactly one ksObjectWrongProjection")
        actual = sorted(xy(o) for o in objects(drawing) if o.DrawingObjectType==5)
        print("centers after loss",actual)
        require(actual==sorted(expected), "no replacement with a nearby edge")


def run(app):
    require(not any(e.LibraryName in ("KptProbe","KptProjection") for e in entries(app)),
            "no loaded test code")
    for name in ("Centers.m3d","Mixed.m3d"):
        path = copy_fixture(name,workdir("lost-"))
        with test_part(app,path,allow_qa=True) as doc:
            check(doc,mixed=name=="Mixed.m3d")
            sketches = cast(doc.TopPart,"IModelContainer").Sketchs
            feature = cast(sketches.Sketch(1),"IFeature7")
            print(name, "initial state",feature.State)
            require(feature.ObjectError==0, "clean starting sketch")
            with edit(sketches.Sketch(0)) as drawing:
                matching = [cast(o,"IDrawingObject") for o in array(drawing.Objects(2))
                            if abs(cast(o,"ICircle").Radius-4.) < 1.e-7]
                require(len(matching)==1 and matching[0].Delete(), "remove only the test source")
            doc.RebuildDocument()
            cast(doc,"IKompasDocument3D1").CompleteRebuildDocument()
            inspect(sketches.Sketch(1),[(26.,18.),(70.,18.),(26.,51.),(70.,51.)])
            # Move all three survivors by different amounts. If any of them took
            # over the lost source the fourth position would not remain unchanged.
            with edit(sketches.Sketch(0)) as drawing:
                for obj in array(drawing.Objects(2)):
                    hole = cast(obj,"ICircle")
                    hole.Xc += hole.Radius
                    require(hole.Update(), "move a surviving hole")
            doc.RebuildDocument()
            inspect(sketches.Sketch(1),[(26.,18.),(75.,18.),(33.,51.),(76.,51.)])
        print("PASS no retargeting",name)
    print("GUI warning on source loss requires a separate check")


if __name__=="__main__":
    run(connect())
