"""Exercise the exported RTW command against a live.py sketch, via SDK calls only."""
from argparse import ArgumentParser
from pathlib import Path
from statistics import median
from tempfile import gettempdir
from time import monotonic, sleep

from inspect_live import context
from catalog import cleanup, entries
from link_probe import objects, constraints
from live import automation
from model import TEST_DIR, cast, require
from protocol import watch


def counters():
    """Optional process-wide resource counts. No access to document contents."""
    try:
        import psutil
        hosts = [p for p in psutil.process_iter(["name"])
                 if (p.info["name"] or "").lower()=="kompas.exe"]
        if len(hosts)==1:
            return (hosts[0].pid, hosts[0].num_handles(),
                    round(hosts[0].memory_info().private/1048576,2))
    except (ImportError, OSError, AttributeError):
        return None
    except psutil.Error:
        return None
    return None


def fingerprint(drawing):
    def one(o):
        p = cast(o, "IDrawingObject1")
        rules = sorted((q.ConstraintType, q.Index, q.PartnerIndex, q.Valid) for q in constraints(o))
        return (p.Id, o.DrawingObjectType, p.Style, rules)
    return sorted(one(o) for o in objects(drawing))


def until(predicate, action):
    deadline = monotonic() + 5.
    while monotonic() < deadline:
        if predicate():
            return
        sleep(.025)
    raise AssertionError("Timeout waiting for " + action)


def test(cycles, config):
    app, model, _, drawing = context()
    sketch = app.ActiveDocument
    before = fingerprint(drawing)
    sdk = automation(app)
    binary = (TEST_DIR.parent / config / "KptProjection/KptProjection.rtw").resolve(strict=True)
    trace = Path(gettempdir()) / "KptProjection.log"
    require(not any(app.IsKompasCommandCheck(i) for i in (10107, 10223)), "inactive native selection")
    require(not cast(sketch, "IKompasDocument2D").UndoContainer, "no prior undo container")
    require(not any(item.LibraryName=="KptProjection" for item in entries(app)),
            "detach in live.py first, no previous registration")
    token = sdk.ksAttachKompasLibrary(str(binary))
    require(token, "load RTW")
    def active():
        return app.Documents.Count == 2 and app.ActiveDocument._oleobj_ == sketch._oleobj_
    def checked():
        return app.IsKompasCommandCheck(10107) and not app.IsKompasCommandCheck(10223)
    durations = []
    print("host PID, handles, private MiB at start",counters())
    try:
        for index in range(cycles):
            require(active() and not checked(), "same isolated sketch")
            messages = watch(trace)
            t = monotonic()
            require(sdk.ksExecuteKompasLibraryCommand(token, 1), "start RTW command")
            until(checked, "standard projection")
            require(active(), "same after start")
            require(app.ExecuteKompasCommand(10107, True), "stop projection")
            until(lambda: not checked(), "end projection")
            until(lambda: " stopped" in messages(), "handler teardown")
            lines = messages()
            require(lines.count(" start mode=") == 1 and lines.count(" stopped") == 1,
                    "exactly one session per call")
            require(lines.count(" activate 10107") == 1, "single process subscription")
            require(lines.count(" sketch handlers released") == 1, "one fragment teardown")
            require(lines.count(" panel tabs=1 mode=101")==1,"one mode panel on startup")
            require(lines.count(" panel remaining=0")==1,"no retained mode tabs after exit")
            require("exception" not in lines and " built=" not in lines, "no write or exception")
            require(not cast(sketch, "IKompasDocument2D").UndoContainer, "no leaked history")
            require(active() and fingerprint(drawing) == before, "unchanged sketch")
            durations.append(round((monotonic() - t) * 1000.))
            if index==0 or (index+1) % 10 == 0 or index == cycles - 1:
                print(f"{index+1}/{cycles}  {durations[-1]} ms",counters(),flush=True)
    finally:
        require(sdk.ksDetachKompasLibrary(token), "unload")
        cleanup(app,"KptProjection",binary)
    print("PASS", config, len(durations), "cycles, median first/last 10 (ms)",
          median(durations[:10]), median(durations[-10:]))
    print("host PID, handles, private MiB after unload",counters())


if __name__ == "__main__":
    parser = ArgumentParser(description="First use detach in live.py, in a QA sketch outside commands.")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--release", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.count <= 100:
        parser.error("The cycle count must be in [1, 100]")
    test(args.count, "Release" if args.release else "Debug")
