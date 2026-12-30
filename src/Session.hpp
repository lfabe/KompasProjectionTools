#pragma once
#include "Kompas.hpp"

namespace kpt {
class Session final : public std::enable_shared_from_this<Session> {
    static constexpr wchar_t restoreWarning[] =
        L"Потеряна связь с моделью. Отмените повтор и укажите источник заново.";
    ksapi::IApplication& app;
    SketchContext ctx;
    ksapi::IProceduresLibraryPtr library;
    ksapi::IPropertyManagerPtr manager;
    ksapi::IPropertyTabPtr modeTab;
    ksapi::IPropertyMultiButtonPtr buttons;
    ksapi::IPropertiesManagerEventsPtr panelEvents;
    ksapi::IDrawingObjectEventsPtr drawings;
    ksapi::IDocumentFrameEventsPtr window;
    ksapi::IApplicationEventsPtr applicationEvents;
    std::array<ksapi::IKompasDocumentEventsPtr, 2> documents;
    CommandState state;
    Pick pick;
    bool updating = false;
    bool collecting = false;
    bool writing = false;
    bool detachedCenters = false;
    std::chrono::steady_clock::time_point promptUntil{};
    bool needPanel = false;
    bool releasingSketch = false;
    bool switchingDocument = false;
    bool checkingNative = false;
    int deferredStop = 0;
    bool panel();
    void closePanel() noexcept;
    void syncPanel();
    void showHelp();
    void button(int id);
    void bind();
    void bindDocument(int index);
    void bindSketch();
    void releaseSketch() noexcept;
    void activate(Mode mode);
    void onProcess(int id, bool begin, int index);
    void onRedraw();
    void settle();
    void release(int stopCommand) noexcept;
    void fail(const char* cause) noexcept;
    bool onLeftDown(int x, int y);
    void completePick();
    void cancelPick();
    void status(const wchar_t* text, int milliseconds=1400);
public:
    Session(ksapi::IApplication& host, SketchContext context)
        : app(host), ctx(std::move(context)) {}
    ~Session() { finish("destroy"); }
    void start();
    bool active() const noexcept { return !state.stopped(); }
    void checkTransition();
    void finish(const char* why, bool stopNative = false) noexcept;
};
} // namespace kpt
