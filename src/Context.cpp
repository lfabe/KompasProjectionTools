#include "Kompas.hpp"

namespace kpt {
using namespace ksapi;

namespace {
IKompasDocument3DPtr editingModel(IApplication& app) {
    auto docs = app.GetDocuments();
    IKompasDocument3DPtr result;
    if (!docs) return {};
    for (int i=0; i<docs->GetCount(); ++i) {
        IKompasDocument3DPtr model = docs->GetItem(i);
        if (!model || !model->IsActive() || !ISketchPtr(model->GetEditObject())) continue;
        if (result || model->IsReadOnly()) return {};
        result = model;
    }
    return result;
}
}

bool inSketch(IApplication& app) {
    IFragmentDocumentPtr fragment(app.GetActiveDocument());
    return fragment && fragment->IsSketch() && editingModel(app) &&
           (!fragment->IsReadOnly() || app.IsKompasCommandCheck(prCreateSketch));
}

bool SketchContext::refresh(IApplication& app) {
    auto active = app.GetActiveDocument();
    if (!model || !model->IsActive() || !active || !sketchDoc || !sketchDoc->IsSketch() ||
        !sketchDoc->IsActive() || model->IsReadOnly()) {
        log("context unavailable active=", sketchDoc && sketchDoc->IsActive(),
            " model=", model && model->IsActive());
        return false;
    }
    ISketchPtr edited(model->GetEditObject());
    if (!edited) return false;
    // Do not ask GetObjectId for an unfinished sketch. In v24 this clears
    // the transient placement in the interface returned by GetEditObject.
    if (edited != sketch) {
        log("sketch changed");
        return false;
    }
    if (active != sketchDoc && active->GetDocumentFrame() != frame) {
        log("active frame changed");
        return false;
    }
    // v24 marks the embedded fragment of an existing sketch read-only
    // even during normal editing. Require a writable parent and the live
    // native editor. Never change the access flags on either document.
    if (sketchDoc->IsReadOnly() &&
        (!app.IsKompasCommandCheck(prCreateSketch) || !sketchDoc->IsEnableUndo() ||
         !app.IsKompasCommandEnable(prProjectionObject))) {
        log("no editable native sketch context");
        return false;
    }
    auto layers = sketchDoc->GetViewsAndLayersManager();
    if (!layers || !layers->GetViews()) return false;
    // Undo and redraw can invalidate the geometric context of a retained ISketch.
    sketch = edited;
    drawing = layers->GetViews()->GetActiveView();
    return bool(drawing);
}

std::optional<SketchContext> SketchContext::resolve(IApplication& app) {
    SketchContext ctx;
    ctx.sketchDoc = app.GetActiveDocument();
    if (!ctx.sketchDoc || !ctx.sketchDoc->IsSketch()) return {};
    ctx.frame = ctx.sketchDoc->GetDocumentFrame();
    ctx.model = editingModel(app);
    if (!ctx.model || !ctx.frame) return {};
    ctx.sketch = ctx.model->GetEditObject();
    if (!ctx.refresh(app)) return {};
    return ctx;
}
} // namespace kpt
