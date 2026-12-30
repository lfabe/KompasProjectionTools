"""Observe a single autosave on live.py QA documents. Never request a save."""
from datetime import datetime, timezone
from time import monotonic, sleep

import pythoncom
from win32com.client.connect import SimpleConnection
from win32com.server.util import wrap

from history_live import show, state
from inspect_live import context
from model import BIN, cast, require


def stamp(*args):
    print(datetime.now(timezone.utc).isoformat(timespec="milliseconds"),*args,flush=True)


def metadata():
    tlb = pythoncom.LoadTypeLib(str(BIN/"kAPI5.tlb"))
    ty = next(tlb.GetTypeInfo(i) for i in range(tlb.GetTypeInfoCount())
              if tlb.GetDocumentation(i)[0]=="ksDocumentFileNotify")
    methods = {}
    for i in range(ty.GetTypeAttr().cFuncs):
        ident = ty.GetFuncDesc(i).memid
        methods[ident] = ty.GetNames(ident)[0]
    return ty.GetTypeAttr().iid, methods


class FileEvents:
    CLSID, _dispid_to_func_ = metadata()
    _public_methods_ = list(_dispid_to_func_.values())

    def _query_interface_(self,iid):
        if iid==self.CLSID:
            return wrap(self)
        return None

    def __init__(self,kind):
        self.kind = kind
        self.saved = self.closed = False

    def __getattr__(self,method):
        if method not in self._public_methods_:
            raise AttributeError(method)
        def event(*args):
            # No API calls from a save notification. Do not log filenames.
            if "Save" in method or "Close" in method:
                stamp(self.kind,method)
                if method=="AutoSaveDocument":
                    self.saved=True
                if method=="CloseDocument":
                    self.closed=True
            elif method in ("BeginProcess","EndProcess"):
                stamp(self.kind,method,args[0] if args else None)
            return True
        return event


def monitor(timeout=660):
    app,model,_,_=context()
    stamp("AutoSave",app.SystemSettings.FilesAutoSaveSwitchOn)
    require(app.SystemSettings.FilesAutoSaveSwitchOn,"autosave already enabled")
    listeners = [FileEvents("part"),FileEvents("sketch")]
    subscriptions = []
    try:
        for doc,listener in zip((cast(model,"IKompasDocument"),app.ActiveDocument),listeners):
            subscriptions.append(SimpleConnection(doc,listener))
        before = state()
        show("before",before)
        stamp("listening")
        deadline=monotonic()+timeout
        while monotonic()<deadline and not any(x.saved or x.closed for x in listeners):
            if pythoncom.PumpWaitingMessages():
                return
            sleep(.03)
        if any(x.saved for x in listeners) and not any(x.closed for x in listeners):
            pythoncom.PumpWaitingMessages()
            after=state()
            require(before[0]==after[0],"same QA copy")
            show("after",after)
        else:
            stamp("no autosave observed")
    finally:
        for subscription in subscriptions:
            subscription.Disconnect()
        stamp("disconnected")


if __name__=="__main__":
    monitor()
