#include "Session.hpp"

namespace kpt {
using namespace ksapi;

void Session::start() {
    auto settings=app.GetSystemSettings();
    log("start mode=project bar=",app.IsKompasCommandCheck(ksCMProcessBarVisible),
        " theme=", settings ? int(settings->GetTheme()) : -1);
    bind();
    if (!window || !documents[0] || !documents[1] || !drawings || !applicationEvents) {
        finish("unavailable events");
        return;
    }
    if (!panel()) {
        finish("panel initialization");
        return;
    }
    activate(Mode::project);
}

void Session::activate(Mode mode) {
    if (!active() || state.pending() || updating || writing) return;
    cancelPick();
    if (!active()) return;
    auto cmd = state.request(mode);
    syncPanel();
    log("mode=",modeName(mode)," request=",cmd);
    // Posting an already checked command toggles it off.
    if (!cmd) return;
    if (app.IsKompasCommandCheck(cmd)) onProcess(cmd,true,1);
    else if (!app.ExecuteKompasCommand(cmd,true)) finish("host refused command");
}

void Session::onProcess(int id, bool begin, int index) {
    if (!active()) return;
    if (id==prUndo || id==prRedo) {
        if(begin) cancelPick();
        log(begin ? "history begin " : "history end ",id);
        // v24 can restore both 2D IDs and their constraint without the 3D
        // source after autosave. Never edit the sketch in a history callback.
        if (!begin && index==0 && !writing && !pick.bindings.empty() &&
            (id==prRedo || detachedCenters) && ctx.refresh(app)) {
            const bool lost=pick.missingSource(ctx);
            log("history check centers=",pick.bindings.size()," missing=",lost);
            if (lost!=detachedCenters) {
                detachedCenters=lost;
                syncPanel();
                if (lost) app.ShowMessageBox(L"КОМПАС восстановил точки центров без связи с моделью. "
                                             L"Нажмите Ctrl+Z и заново укажите ребро или грань.",
                                             L"Спроецировать с центрами",
                                             ksMessageWarning,ksButtonSetOk,false);
            }
        }
        return;
    }
    if (id!=prProjectionObject && id!=prIntersectionsObject) {
        if (begin && (index==1 || state.process()!=0 ||
                      !app.IsKompasCommandCheck(nativeCommand(state.mode()))))
            finish("other process");
        return;
    }
    log(begin ? "activate " : "deactivate ",id," doc=",index," projection=",
        app.IsKompasCommandCheck(prProjectionObject)," intersection=",app.IsKompasCommandCheck(prIntersectionsObject));
    if (!begin) {
        if (state.process()==id) {
            cancelPick();
            state.deactivated(id);
            needPanel=false;
            // The fragment may be destroyed before DeactivateDocument has
            // finished. Release its subscriptions while it is still valid.
            // A transition requested by our own panel stays in this sketch.
            if (!state.pending() && !writing && active()) releaseSketch();
        }
        return;
    }
    state.activated(id);
    if (state.pending() || id != state.process()) return;
    if (!ctx.sketchDoc) {
        auto current=SketchContext::resolve(app);
        if (!current || current->model!=ctx.model || current->sketch!=ctx.sketch) {
            finish("different sketch after native switch");
            return;
        }
        ctx=std::move(*current);
        bindSketch();
        if (!window || !documents[0] || !drawings || !panel()) {
            finish("restore sketch interface",true);
            return;
        }
        log("resumed native switch");
    }
    syncPanel();
    // Native intersection owns the selection table, phantom, styles and OK.
    // Its built-in switch back to projection reactivates this manager.
    if (id==prProjectionObject) {
        needPanel=true;
        manager->SetActive(true);
    }
}

void Session::checkTransition() {
    if (!active() || !state.betweenProcesses() || releasingSketch || checkingNative || writing) return;
    checkingNative=true;
    safely([&] {
        if (!app.IsKompasCommandCheck(prProjectionObject) &&
            !app.IsKompasCommandCheck(prIntersectionsObject)) {
            finish("native process ended");
        }
    });
    checkingNative=false;
}

void Session::settle() {
    if (!active() || updating || writing || releasingSketch) return;
    if (state.betweenProcesses()) checkTransition();
    else if (needPanel && state.process() == prProjectionObject) {
        needPanel=false;
        manager->SetActive(true);
    }
}

void Session::cancelPick() {
    if (pick.container) log("cancelled pick token=",pick.generation," generation=",state.generation());
    state.invalidatePick();
    if (!writing && !pick.end()) fail("history closure");
}

bool Session::onLeftDown(int x,int y) {
    settle();
    if (!active() || state.mode()!=Mode::centers) return true;
    if (writing || state.pending()) return false;
    if (detachedCenters) {
        status(restoreWarning,5000);
        return false;
    }
    cancelPick();
    if (!active()) return false;
    if (!state.canBuild(state.generation()) || !app.IsKompasCommandCheck(prProjectionObject)) {
        finish("no active projection");
        return true;
    }
    if (!manager->IsActive()) {
        // Opening the model tree also deactivates this tab. It is not a
        // request to project a whole outline. Restoring a docked panel can
        // change the viewport, so never replay the old mouse coordinates.
        log("centers restored after tab switch");
        manager->SetActive(true);
        status(L"Выбраны центры окружностей. Укажите ребро или грань ещё раз.",3000);
        return false;
    }
    if (!ctx.refresh(app)) {
        fail("lost sketch");
        return false;
    }
    auto frame = ctx.model->GetDocumentFrame();
    std::vector<double> ray(6);
    if (!frame || !frame->GetPickRay(x,y,ray[0],ray[1],ray[2],ray[3],ray[4],ray[5])) {
        status(L"Не удалось определить направление выбора");
        return false;
    }
    IFindObject3DParametersPtr filter(ctx.model->GetInterface(ksObjectFindObject3DParameters));
    if (!filter) {
        fail("no model pick filter");
        return false;
    }
    auto hit=ctx.model->FindNearestObject(ray,filter);
    log("pick mode=centers source=",hit ? int(hit->GetModelObjectType()) : 0);
    const auto action = hit ? pick.begin(ctx,hit) : Action::nothing;
    switch (action) {
    case Action::nothing:
        status(L"Подходящих окружностей нет");
        return false;
    case Action::alreadyLinked:
        status(L"Для выбранных окружностей центры уже построены");
        return false;
    case Action::ambiguous:
        status(L"Не удалось однозначно определить источник. Укажите круглое ребро.");
        return false;
    case Action::reuse:
    case Action::project:
        break;
    }
    pick.generation=state.generation();
    if (action == Action::reuse) {
        completePick();
        return false;
    }
    return true;
}

void Session::completePick() {
    if (writing || !pick.container) return;
    const bool valid=state.canBuild(pick.generation);
    const bool checked=app.IsKompasCommandCheck(prProjectionObject);
    const bool visible=manager && manager->IsActive();
    const bool same=ctx.refresh(app);
    if (!valid || !checked || !visible || !same) {
        log("rejected release valid=",valid," checked=",checked," active=",visible," same=",same);
        cancelPick();
        if (valid && active()) fail("lost selection context");
        return;
    }
    writing = true;
    Result result{Outcome::uncertain};
    safely([&] {
        result = pick.commit(ctx,[&] { return state.canBuild(pick.generation); });
    });
    const bool closed = pick.end();
    writing=false;
    if (!active()) {
        release(deferredStop);
        return;
    }
    if (!closed || result.outcome == Outcome::uncertain) {
        fail(!closed ? "could not close history" : "unverified result");
        return;
    }
    switch (result.outcome) {
    case Outcome::created: syncPanel(); break;
    case Outcome::empty: status(L"Подходящих окружностей нет"); break;
    case Outcome::rolledBack:
        status(L"Построение отменено. В истории может остаться пустой шаг.",5000);
        break;
    case Outcome::uncertain: return;
    }
    if (active() && ctx.sketchDoc) ctx.sketchDoc->RedrawDocument(ksRedrawFull);
}

void Session::onRedraw() {
    if (!active() || collecting || writing) return;
    collecting=true;
    safely([&] {
        settle();
        // A paint by itself can never cause a write. Only an open pick may
        // collect candidate IDs here. MouseUp confirms the complete result.
        if (state.canBuild(pick.generation) && pick.container)
            pick.observeAll(ctx);
    });
    collecting=false;
}

void Session::fail(const char* cause) noexcept {
    if (!active()) return;
    safely([&] {
        auto error = app.GetKompasError();
        log("failure=",cause," sdk=",error ? error->GetCode() : 0);
    });
    finish(cause,true);
    safely([&] {
        app.ShowMessageBox(
            L"Не удалось проверить результат последнего выбора. Команда остановлена. "
            L"Проверьте эскиз перед продолжением. Журнал находится в %TEMP%\\KptProjection.log.",
            L"Спроецировать с центрами",ksMessageWarning,ksButtonSetOk,false);
    });
}

void Session::finish(const char* why,bool stopNative) noexcept {
    const int running=state.process();
    if (!state.stop()) return;
    log("stop reason=",why," mode=",modeName(state.mode())," process=",running);
    // A host notification can be re-entrant during Update. Revoke authority
    // immediately, keep interfaces alive only until the outer callback returns.
    deferredStop = stopNative ? running : 0;
    if (!writing) release(deferredStop);
}

void Session::releaseSketch() noexcept {
    if (releasingSketch || !ctx.sketchDoc) return;
    releasingSketch=true;
    safely([&]{ if (window) window->RemoveAllHandlers(owner); });
    safely([&]{ if (drawings) drawings->RemoveAllHandlers(); });
    safely([&]{ if (documents[0]) documents[0]->RemoveAllHandlers(owner); });
    closePanel();
    drawings=nullptr;
    documents[0]=nullptr;
    window=nullptr;
    ctx.frame=nullptr;
    ctx.drawing=nullptr;
    ctx.sketchDoc=nullptr;
    releasingSketch=false;
    log("sketch handlers released");
}

void Session::release(int running) noexcept {
    pick.end();
    if (running) safely([&] {
        // A toggle follows the current window. Never send one to a different
        // document when KOMPAS has just switched to another tab.
        if (ctx.model && ctx.sketchDoc && switchingDocument) {
            log("stop on model running=",ctx.model->IsActiveProcessRunning(),
                " active=",ctx.model->IsActive()," fragment=",ctx.sketchDoc->IsActive());
            app.StopCurrentProcess(true,ctx.model);
        } else if (ctx.sketchDoc && ctx.sketchDoc->IsActive() && app.IsKompasCommandCheck(running))
            app.ExecuteKompasCommand(running,true);
    });
    safely([&]{ if (applicationEvents) applicationEvents->RemoveAllHandlers(owner); });
    safely([&]{ if (documents[1]) documents[1]->RemoveAllHandlers(owner); });
    releaseSketch();
    safely([&] {
        applicationEvents=nullptr;
        documents={};
        ctx={};
    });
    log("stopped");
}
} // namespace kpt
