#include "Session.hpp"

namespace kpt {
using namespace ksapi;

void Session::bindDocument(int i) {
    auto weak = weak_from_this();
    auto events = documents[i];
    if (!events) return;
    auto process=[weak,i](int id,bool begin) {
        safely([&] { if(auto self=weak.lock()) self->onProcess(id,begin,i); });
    };
    events->AddProcessActivate(owner,[process](int id) { process(id,true); return true; });
    events->AddProcessDeactivateHandler(owner,[process](int id) { process(id,false); });
    // History actions in the sketch fragment can run without activating a
    // different command. Do not let an interrupted click consume their IDs.
    events->AddBeginProcessHandler(owner,[process](int id) {
        if (id==prUndo || id==prRedo) process(id,true);
        return true;
    });
    events->AddEndProcessHandler(owner,[process](int id,bool) {
        if (id==prUndo || id==prRedo) process(id,false);
        return true;
    });
    events->AddBeginCloseDocumentHandler(owner,[weak] {
        if(auto self=weak.lock()) self->finish("document close");
        return true;
    });
    events->AddDeactivateDocumentHandler(owner,[weak,i] {
        if(auto self=weak.lock(); self && self->active()) {
            self->switchingDocument = true;
            log("deactivating document=",i);
            self->finish("document switch",true);
        }
    });
}

void Session::bindSketch() {
    auto weak = weak_from_this();
    documents[0] = ctx.sketchDoc->Events();
    bindDocument(0);
    drawings = ctx.sketchDoc->GetObject2DEvents(owner);
    if (!drawings) return;
    drawings->AddCreateObjectHandler([weak](const auto& items) {
        safely([&] {
            auto self=weak.lock();
            if (!self || self->writing || !self->pick.container ||
                !self->state.canBuild(self->pick.generation)) return;
            for(auto& obj:items) if(obj) self->pick.observe(obj->GetId());
        });
        return true;
    });
    window = ctx.frame->Events();
    if (!window) return;
    window->AddClosePaintHandler(owner,[weak](const auto&) {
        safely([&]{ if(auto self=weak.lock()) self->onRedraw(); });
    });
    window->AddClosePaintGlHandler(owner,[weak](uint32_t,const auto&) {
        safely([&]{ if(auto self=weak.lock()) self->onRedraw(); });
    });
    window->AddMouseDownHandler(owner,[weak](const auto& keys,int x,int y) {
        bool pass=true;
        safely([&] {
            if (auto self=weak.lock(); self && self->active() && keys && keys->IsMouseLeftButton()) {
                pass=self->state.mode()!=Mode::centers;
                try { pass=self->onLeftDown(x,y); }
                catch (...) { self->fail("mouse down exception"); throw; }
            }
        });
        return pass;
    });
    window->AddMouseUpHandler(owner,[weak](const auto&,int,int) {
        safely([&] {
            if (auto self=weak.lock(); self && self->active()) {
                try { self->completePick(); }
                catch (...) { self->fail("mouse up exception"); throw; }
            }
        });
        return true;
    });
    window->AddMouseDblClickHandler(owner,[weak](const auto& keys,int,int) {
        bool pass=true;
        safely([&] {
            if (auto self=weak.lock(); self && self->active() && keys && keys->IsMouseLeftButton())
                pass=self->state.mode()!=Mode::centers;
        });
        return pass;
    });
    window->AddMouseMoveHandler(owner,[weak](const auto&,int,int) {
        safely([&] {
            auto self=weak.lock();
            if (!self || !self->active() || self->writing) return;
            self->settle();
            if (!self->active()) return;
            if (self->promptUntil.time_since_epoch().count() &&
                std::chrono::steady_clock::now() >= self->promptUntil) self->syncPanel();
        });
        return true;
    });
    window->AddCloseHandler(owner,[weak] {
        if(auto self=weak.lock()) self->finish("frame close");
    });
}

void Session::bind() {
    // Each callback pins its original session only for the duration of a call.
    auto weak = weak_from_this();
    documents[1] = ctx.model->Events();
    bindDocument(1);
    bindSketch();
    applicationEvents = app.Events();
    if (!applicationEvents) return;
    applicationEvents->AddChangeActiveDocumentHandler(owner,[weak](const auto&) {
        if (auto self=weak.lock(); self && self->state.betweenProcesses())
            self->finish("left sketch");
    });
    applicationEvents->AddKeyDownHandler(owner,[weak](int& key,int,const auto&) {
        bool pass=true;
        safely([&] {
            if (auto self=weak.lock(); self && self->active()) {
                if (key==27) self->finish("Esc");
                else if (key==112 && self->manager && self->manager->IsActive()) {
                    pass=false;
                    self->showHelp();
                }
            }
        });
        return pass;
    });
    applicationEvents->AddApplicationDestroyHandler(owner,[weak] {
        if(auto self=weak.lock()) self->finish("host close");
    });
    applicationEvents->AddChangeThemeHandler(owner,[weak](ksThemeEnum) {
        safely([&] { if(auto self=weak.lock(); self && self->active()) self->syncPanel(); });
        return true;
    });
}
} // namespace kpt
