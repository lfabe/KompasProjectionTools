#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <limits>
#include <numbers>
#include <optional>
#include <string_view>
#include <unordered_set>
#include <vector>

namespace kpt {
enum class Mode : int { project = 101, intersect = 102, centers = 103 };
enum class Panel { independentManager };
enum class Selection { kompasCommands };
struct Interaction {
    Panel panel;
    Selection selection;
};

constexpr Interaction PlanSketchInteraction() {
    return {Panel::independentManager, Selection::kompasCommands};
}
constexpr bool UsesIndependentPropertyManager(Interaction plan) {
    return plan.panel == Panel::independentManager;
}
constexpr bool UsesNativeKompasProjectionCommands(Interaction plan) {
    return plan.selection == Selection::kompasCommands;
}
static_assert(UsesIndependentPropertyManager(PlanSketchInteraction()));
static_assert(UsesNativeKompasProjectionCommands(PlanSketchInteraction()));

constexpr std::optional<Mode> modeFromButton(int button) {
    switch (button) {
    case 101: return Mode::project;
    case 102: return Mode::intersect;
    case 103: return Mode::centers;
    default: return std::nullopt;
    }
}
constexpr int nativeCommand(Mode mode) {
    return mode == Mode::intersect ? 10223 : 10107;
}

constexpr std::string_view modeName(Mode mode) {
    switch (mode) {
    case Mode::project: return "project";
    case Mode::intersect: return "intersect";
    case Mode::centers: return "centers";
    }
    return "unknown";
}

// Native commands are posted. An old selection must lose its authority before
// ExecuteKompasCommand returns and before the next process becomes active.
class CommandState {
    Mode mode_ = Mode::project;
    int active_ = 0;
    int requested_ = 0;
    bool stopped_ = false;
    bool between_ = false;
    std::uint64_t generation_ = 1;
public:
    Mode mode() const { return mode_; }
    int process() const { return active_; }
    bool stopped() const { return stopped_; }
    bool pending() const { return requested_ != 0; }
    bool betweenProcesses() const { return between_; }
    std::uint64_t generation() const { return generation_; }
    bool canBuild(std::uint64_t token) const {
        return !stopped_ && !pending() && token == generation_ &&
            mode_ == Mode::centers && active_ == nativeCommand(Mode::centers);
    }
    // Returns a native command to start, or zero if only the mode changed.
    int request(Mode next) {
        if (stopped_ || pending()) return 0;
        if (mode_ != next) ++generation_;
        mode_ = next;
        between_ = false;
        if (active_ != nativeCommand(next)) requested_ = nativeCommand(next);
        return requested_;
    }
    void activated(int id) {
        if (stopped_ || (pending() && requested_ != id)) return;
        if (id != nativeCommand(Mode::project) && id != nativeCommand(Mode::intersect)) return;
        if (active_ != id) ++generation_;
        active_ = id;
        requested_ = 0;
        between_ = false;
        if (id == nativeCommand(Mode::intersect)) mode_ = Mode::intersect;
        else if (mode_ == Mode::intersect) mode_ = Mode::project;
    }
    void deactivated(int id) {
        if (stopped_ || id != active_) return;
        ++generation_;
        active_ = 0;
        between_ = !pending();
    }
    void invalidatePick() { ++generation_; }
    bool stop() {
        if (stopped_) return false;
        stopped_ = true;
        ++generation_;
        requested_ = active_ = 0;
        between_ = false;
        return true;
    }
};

using ObjectId = std::int64_t;

// IDs belong to one sketch edit only. They identify observations, never ownership.
class DrawingObjectIdTracker {
    std::unordered_set<ObjectId> known_;
public:
    bool observe(ObjectId id) { return id > 0 && known_.insert(id).second; }
    void clear() { known_.clear(); }
    bool contains(ObjectId id) const { return known_.contains(id); }
    size_t size() const noexcept { return known_.size(); }
    bool operator==(const DrawingObjectIdTracker&) const = default;
};

struct Point {
    double x = 0, y = 0;
};
inline double distance(Point a, Point b) {
    return std::hypot(a.x - b.x, a.y - b.y);
}
inline bool finite(Point p) { return std::isfinite(p.x) && std::isfinite(p.y); }

// KOMPAS v24 projects 3D points into the supporting plane's base axes.
// Native curves are stored relative to the origin and axes of the sketch.
class SketchAxes {
    Point origin;
    double cosine, sine;
    bool leftHanded;
public:
    SketchAxes(Point offset, double degrees, bool left)
        : origin(offset), leftHanded(left) {
        const double radians = std::remainder(degrees,360.) * (std::numbers::pi / 180.);
        cosine = std::cos(radians);
        sine = std::sin(radians);
    }
    Point local(Point plane) const {
        const double dx=plane.x-origin.x, dy=plane.y-origin.y;
        const double x=cosine*dx + sine*dy;
        return {leftHanded ? -x : x, cosine*dy - sine*dx};
    }
};

struct Circle {
    Point center;
    double radius;
};

// Only for closed circular candidates. The support is always the native curve.
// Opposite parameters supply the centre, the other samples reject ellipses.
template<class Evaluate>
std::optional<Circle> fullCircle(bool circularType, bool closed, double low, double high,
                                  Evaluate pointAt) {
    if (!circularType || !closed || !std::isfinite(high - low) || low >= high)
        return {};
    std::array<Point, 17> p{};
    double scale = 1;
    for (size_t i = 0; i < p.size(); ++i) {
        const double t = std::lerp(low, high, double(i) / 16);
        if (!pointAt(t, p[i]) || !finite(p[i]))
            return {};
        scale = std::max({scale, std::abs(p[i].x), std::abs(p[i].y)});
    }
    Point center{p[0].x + (p[8].x - p[0].x) * 0.5,
                 p[0].y + (p[8].y - p[0].y) * 0.5};
    const double radius = distance(p[0], center);
    const double eps = std::max({1e-9, radius * 1e-10,
                                 scale * 16 * std::numeric_limits<double>::epsilon()});
    if (!std::isfinite(radius) || radius <= 8 * eps || distance(p.front(), p.back()) > eps)
        return {};
    // Uniform parameter steps on a circular edge traverse one full turn.
    // Reject a reversed section, repeated turns or a spurious closing chord.
    const auto chord = 2. * std::sin(std::numbers::pi / 16.) * radius;
    double orientation = 0.;
    for (size_t i = 0; i < p.size(); ++i) {
        if (std::abs(distance(p[i], center) - radius) > eps) return {};
        if (i == 0) continue;
        if (std::abs(distance(p[i-1],p[i]) - chord) > 3*eps) return {};
        const double cross = (p[i-1].x - center.x)*(p[i].y - center.y)
                           - (p[i-1].y - center.y)*(p[i].x - center.x);
        if (!std::isfinite(cross) || !cross || (i > 1 && std::signbit(cross)!=std::signbit(orientation)))
            return {};
        orientation = cross;
    }
    if (distance(p[4], p[12]) < 2 * radius - 2 * eps) return {};
    // Reject a curve that walks the same diameter back and forth. For a circle
    // the two quarter samples must be perpendicular to the starting radius.
    if (std::abs(distance(p[0], p[4]) - std::sqrt(2.) * radius) > 3 * eps)
        return {};
    return Circle{center, radius};
}
} // namespace kpt
