#include "Session.hpp"

namespace {
using namespace kpt;
ksapi::IApplication* host = nullptr;
std::shared_ptr<Session> session;

void run(unsigned int id, ksapi::ksRunCommandModeEnum) noexcept {
    if (id != commandId || !host) return;
    try {
        if (session) session->checkTransition();
        if (session && session->active()) return;
        auto ctx = SketchContext::resolve(*host);
        if (!ctx) {
            log("start refused: no unique editable sketch");
            return;
        }
        auto next = std::make_shared<Session>(*host, std::move(*ctx));
        session = next;
        next->start();
    } catch (...) {
        log("start exception");
        if (session) session->finish("start exception",true);
    }
}

void state(int id, bool& enabled, int& checked, std::wstring& reason) noexcept {
    if (id != commandId) return;
    enabled = false;
    checked = 0;
    safely([&] {
        if (session) session->checkTransition();
        checked = session && session->active();
        enabled = host && !checked && inSketch(*host);
        if (!enabled && !checked) reason = L"Войдите в режим редактирования эскиза";
    });
}
}

APP_EXP_FUNC(bool) LoadKompasLibrary(ksapi::IApplication& app,
                                     ksapi::IKompasLibraryActions& actions) {
    try {
        host = &app;
        int major{}, minor{}, release{}, build{};
        app.GetSystemVersion(major, minor, release, build);
        log("load KptProjection ",version," KOMPAS ",major,".",minor,".",release,".",build);
        actions.AddRunCommandHandler(run);
        actions.AddGetCommandStateHandler(state);
        actions.AddGetApplicationVersion([](int32_t& a, int32_t& b, int32_t& c, int32_t& d) {
            constexpr int numbers[] = {KPT_VERSION_RESOURCE};
            a=numbers[0]; b=numbers[1]; c=numbers[2]; d=numbers[3];
        });
        return true;
    } catch (...) {
        host = nullptr;
        return false;
    }
}
APP_EXP_FUNC(void) UnloadKompasLibrary() {
    // v24 can also invoke the export after reading library metadata, without
    // a preceding LoadKompasLibrary for a command-hosting instance.
    if (!host && !session) return;
    if (session) session->finish("unload",true);
    session.reset();
    host = nullptr;
    log("unload");
}
