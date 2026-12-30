#pragma once
#include "Batch.hpp"
#include "Version.h"
#include <KsAPI.h>
#include <KompasLibraryActions.h>
#include <filesystem>
#include <fstream>
#include <memory>
#include <string>
#include <string_view>
#include <utility>
#include <chrono>
#include <functional>

namespace kpt {
static_assert(nativeCommand(Mode::project) == prProjectionObject);
static_assert(nativeCommand(Mode::intersect) == prIntersectionsObject);
inline constexpr wchar_t owner[] = L"KptProjection.2";
inline constexpr wchar_t monoFont[] = L"KPT Projection Mono";
inline constexpr auto version = KPT_VERSION;
inline constexpr int commandId = 1;

template<class... T> void log(T&&... msg) noexcept {
    try {
        namespace fs = std::filesystem;
        auto file = fs::temp_directory_path() / "KptProjection.log";
        std::error_code ec;
        if (fs::is_regular_file(file, ec) && fs::file_size(file, ec) >= 512 * 1024) {
            auto prev = file;
            prev.replace_extension("old.log");
            fs::rename(file, prev, ec);
            if (ec) return;
        }
        std::ofstream out(file, std::ios::app);
        const auto now=std::chrono::system_clock::now().time_since_epoch();
        out << std::chrono::duration_cast<std::chrono::milliseconds>(now).count() << " ";
        (out << ... << std::forward<T>(msg)) << '\n';
    } catch (...) {}
}

template<class F> void safely(F&& f) noexcept {
    try { f(); }
    catch (const std::exception& ex) { log("sdk exception ", ex.what()); }
    catch (...) { log("sdk exception"); }
}

bool inSketch(ksapi::IApplication& app);

struct SketchContext {
    ksapi::IFragmentDocumentPtr sketchDoc;
    ksapi::IKompasDocument3DPtr model;
    ksapi::ISketchPtr sketch;
    ksapi::IDrawingContainerPtr drawing;
    ksapi::IDocumentFramePtr frame;
    // AddProjectionOf returns exact handles in a programmatic BeginEdit.
    // A GUI session never supplies this evidence and must see full definition.
    const DrawingObjectIdTracker* directProjections = nullptr;
    bool projectionEvidence(const ksapi::IDrawingObjectPtr& object) const {
        return directProjections ? directProjections->contains(object->GetId()) :
            object->GetConstraintsState()==ksObjectStateFullDefined;
    }
    bool refresh(ksapi::IApplication&);
    static std::optional<SketchContext> resolve(ksapi::IApplication& app);
};

class History final {
    ksapi::IFragmentDocumentPtr document;
public:
    History() = default;
    History(const History&) = delete;
    History& operator=(const History&) = delete;
    ~History() { close(); }
    explicit operator bool() const { return bool(document); }
    bool valid() const;
    bool open(const SketchContext&);
    bool close() noexcept;
};

std::optional<Circle> projectedCircle(const ksapi::IDrawingObjectPtr&);
ObjectId linkedCenter(const ksapi::IDrawingObjectPtr&);
Sources linkedEdges(const SketchContext&);
bool sameShape(const ksapi::IDrawingObjectPtr&, const Edge&);
DrawingObjectIdTracker snapshot(const SketchContext&);

struct Pick {
    std::vector<Edge> edges;
    DrawingObjectIdTracker before;
    History container;
    std::uint64_t generation = 0;
    DrawingObjectIdTracker detected;
    std::vector<ObjectId> candidates;
    std::vector<CenterBinding> bindings;
    bool missingSource(const SketchContext& ctx) const;
    void observe(ObjectId id);
    void observeAll(const SketchContext& ctx);
    Action begin(const SketchContext&, const ksapi::IModelObjectPtr&);
    Result commit(const SketchContext&, const std::function<bool()>& canWrite);
    bool end() noexcept;
};

struct ModeDef {
    Mode mode;
    int glyph;
    const wchar_t* title;
    const wchar_t* prompt;
};
inline constexpr ModeDef modes[] = {
    {Mode::project, 0xE111, L"Спроецировать объект",
        L"Укажите вершину, ребро или грань для проецирования"},
    {Mode::intersect, 0xE112, L"Объекты пересечения",
        L"Список объектов и подтверждение доступны на штатной вкладке «Параметры»"},
    {Mode::centers, 0xE103, L"Спроецировать центры окружностей",
        L"Укажите круглое ребро или грань для проецирования центров"}
};
inline const ModeDef& definition(Mode mode) {
    return modes[static_cast<int>(mode) - static_cast<int>(Mode::project)];
}
} // namespace kpt
