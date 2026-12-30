"""Sequential KOMPAS v24 checks on isolated, invisible fixture copies."""
from contextlib import redirect_stdout
from datetime import datetime, timezone
from hashlib import sha256
from io import StringIO
import sys

from catalog import entries, registrations
from check_motion import follow_all
from check_saved import verify_saved
from live import automation
from model import TEST_DIR, MODELS, connect, only_qa_sketch, require, workdir
import link_probe
import lost_source
import load
import native


def run_checks():
    app = connect()
    require(app.Documents.Count == 0 or only_qa_sketch(app), "a vacant application or detached QA sketch")
    sdk = automation(app)
    libraries = app.LibraryManager.ProceduresLibraries
    before = (app.Documents.Count,registrations(app))
    root = TEST_DIR.parent
    folders = ["Debug","Release"]
    faults = ["Debug-"+f for f in ("Style","SecondLink","Exception")]
    artifacts = [root/m/"KptProjection/KptProjection.rtw" for m in folders]
    artifacts.extend(root/(m+"-Probe")/"KptProbe.rtw" for m in ["Release",*faults])

    def restored():
        require(not any(e.LibraryName in ("KptProbe","KptProjection") for e in entries(app)),
                "no test registrations")
        require((app.Documents.Count,registrations(app))==before,
                "unchanged document count and exact registrations including paths, folders and flags")

    restored()
    print(datetime.now(timezone.utc).isoformat(timespec="seconds"),app.ApplicationName(True))
    print("before rows",libraries.Count,"configured",len(before[1]))
    for path in artifacts:
        print(sha256(path.read_bytes()).hexdigest(),path.relative_to(root).as_posix())
    for config in folders:
        load.run(config)
        restored()
    link_probe.run()
    print("PASS support comparison")
    for name in ("Mixed.m3d","Centers.m3d"):
        verify_saved(app,MODELS/name,name=="Mixed.m3d")
        follow_all(app,MODELS/name)
    lost_source.run(app)
    restored()
    for which in (*native.MODELS,*native.SIDE):
        if which!="fault":
            native.run(app,sdk,"Release",which)
            restored()
    for config in faults:
        native.run(app,sdk,config,"fault")
        restored()
    print("after rows",libraries.Count,"configured",len(registrations(app)))
    print("PASS all SDK checks, document count and all configured libraries restored")


def main():
    report = workdir("report-")/"sdk.txt"
    buffer = StringIO()
    ok = False
    try:
        with redirect_stdout(buffer):
            run_checks()
        ok = True
    finally:
        # Keep the protocol usable on a different workstation.
        record = buffer.getvalue().replace(str(TEST_DIR.resolve()),"out/fixtures").replace("\\","/")
        if not ok:
            record += "\nINCOMPLETE\n"
        report.write_text(record,encoding="utf-8")
        for line in record.splitlines():
            if line.startswith(("PASS ","restored objects=","unidentified objects","negative picks=")):
                print(line)
        print("Protocol",report)
        sys.stdout.flush()


if __name__ == "__main__":
    main()
