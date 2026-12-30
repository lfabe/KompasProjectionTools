#pragma once
#include "Projection.hpp"
#include <compare>
#include <set>
#include <string>
#include <utility>

namespace kpt {

// Both fields come from the model document, never from screen or sketch coordinates.
// The empty instance denotes the root part of this document.
struct Source {
    std::wstring instance;
    std::wstring edge;
    auto operator<=>(const Source&) const = default;
};
using Sources = std::set<Source>;

// Session-local evidence only. Never keep model or sketch interfaces alive
// through an Undo. A restored point and support can still be detached in 3D.
struct CenterBinding {
    Source source;
    ObjectId support;
    ObjectId point;
};

template<class Paired>
bool missingRestoredSource(const std::vector<CenterBinding>& bindings, const Sources& sources,
                           const DrawingObjectIdTracker& present, Paired stillPaired) {
    for (const auto& item : bindings) {
        if (!sources.contains(item.source) && present.contains(item.support) &&
            present.contains(item.point) && stillPaired(item.support,item.point)) return true;
    }
    return false;
}

inline constexpr double matchTolerance = 1e-7;
inline bool coincident(Circle a, Circle b) {
    return std::abs(a.radius - b.radius) <= matchTolerance &&
           distance(a.center, b.center) <= matchTolerance;
}

struct Edge {
    Source source;
    std::optional<Circle> circle;
    std::array<Point, 5> samples{};
    ObjectId existing = 0;
    ObjectId center = 0;
    int style = 0;
    int layer = 0;
};

struct SavedSupport {
    ObjectId id;
    Circle circle;
    ObjectId center;
    int style = 0;
    int layer = 0;
};

enum class Action { nothing, reuse, project, ambiguous, alreadyLinked };

// A prior support can be reused only for a circular source that already
// occurs in the sketch links. Keep the component in the comparison.
inline bool needsSavedSupports(const std::vector<Edge>& edges, const Sources& links) {
    return std::any_of(edges.begin(),edges.end(),[&](const Edge& e) {
        return e.circle && links.contains(e.source);
    });
}

// A geometric match alone is never a reason to adopt a prior circle.
// KOMPAS can retain the source link of an undone projection until EndEdit.
// A single, still present, fully defined support must also be identified.
inline Action prepare(std::vector<Edge>& edges, const Sources& links,
                      const std::vector<SavedSupport>& saved) {
    Sources seen;
    DrawingObjectIdTracker claimed;
    Action action = Action::nothing;
    for (auto& e : edges) {
        if (e.source.edge.empty() || !seen.insert(e.source).second) return Action::ambiguous;
        e.existing = e.center = 0;
        if (!e.circle) continue;
        if (links.contains(e.source)) {
            for (const auto& s : saved) {
                if (!coincident(s.circle, *e.circle)) continue;
                if (e.existing || !claimed.observe(s.id)) return Action::ambiguous;
                e.existing = s.id;
                e.center = s.center;
                e.style = s.style;
                e.layer = s.layer;
            }
        }
        if (!e.existing) action = Action::project;
        else if (!e.center && action != Action::project) action = Action::reuse;
        else if (action == Action::nothing) action = Action::alreadyLinked;
    }
    return action;
}

struct Projection {
    ObjectId id;
    size_t edge;
};

// A greedy assignment would give ownership of an arbitrary object to the first
// notification. Resolve both directions before allowing any deletion or write.
class Matches {
    std::vector<ObjectId> owner_;
    bool ambiguous_ = false;
public:
    explicit Matches(size_t edgeCount) : owner_(edgeCount) {}
    template<class Predicate>
    void add(ObjectId id, Predicate matches) {
        std::optional<size_t> only;
        bool conflict = false;
        for (size_t i = 0; i < owner_.size(); ++i) {
            if (!matches(i)) continue;
            if (only || owner_[i] != 0) {
                if (only) owner_[*only] = -1;
                owner_[i] = -1;
                conflict = true;
            }
            only = i;
        }
        if (only && !conflict && id > 0) owner_[*only] = id;
        else ambiguous_ = true;
    }
    bool ambiguous() const { return ambiguous_; }
    std::vector<Projection> confirmed() const {
        std::vector<Projection> result;
        for (size_t i = 0; i < owner_.size(); ++i)
            if (owner_[i] > 0) result.push_back({owner_[i],i});
        return result;
    }
};

struct Plan {
    std::vector<ObjectId> supports;  // includes pre-existing projections
    std::vector<ObjectId> discard;   // native side products, never old objects
    std::vector<ObjectId> fresh;     // complete rollback set for this pick
};

// 'matched' contains only unique, geometrically checked projections. If even
// one new ID cannot be proven, the SDK adapter must stop and never delete it.
inline std::optional<Plan> makePlan(const std::vector<Edge>& edges,
                                    const DrawingObjectIdTracker& before,
                                    const Sources& links,
                                    const std::vector<Projection>& matched) {
    Plan plan;
    std::vector<ObjectId> projections(edges.size());
    DrawingObjectIdTracker claimed;
    for (const auto& m : matched) {
        if (m.edge >= edges.size() || projections[m.edge] || !claimed.observe(m.id) ||
            before.contains(m.id) || !links.contains(edges[m.edge].source)) return {};
        projections[m.edge] = m.id;
        plan.fresh.push_back(m.id);
    }
    for (size_t i = 0; i < edges.size(); ++i) {
        const auto& edge = edges[i];
        auto id = projections[i];
        if (edge.circle) {
            if (!links.contains(edge.source) || (!id && !edge.existing)) return {};
            if (edge.existing && !before.contains(edge.existing)) return {};
            if (!edge.center) plan.supports.push_back(edge.existing ? edge.existing : id);
        }
        if (id && (!edge.circle || edge.existing)) plan.discard.push_back(id);
    }
    return plan;
}

enum class Outcome { empty, created, rolledBack, uncertain };
struct Result {
    Outcome outcome;
    size_t count = 0;
};

// Disabling Undo during close can leave dangling 3D links after a retry
// in v24, even when the 2D snapshot is identical. Always close normally.
template<class Document>
bool closeOwnedHistory(const Document& doc) noexcept {
    try {
        if (!doc->IsUndoContainer()) return false;
    } catch (...) { return false; }
    // Retry only when the host confirms our synchronous close left the
    // group open. Any failure still stops this session.
    bool ok=true;
    for (int attempt=0; attempt<2; ++attempt) {
        try { doc->SetUndoContainer(false); }
        catch (...) { ok=false; }
        try {
            if (!doc->IsUndoContainer()) return ok && doc->IsEnableUndo();
        } catch (...) { return false; }
        ok=false;
    }
    return false;
}

// A failed delete must not prevent the remaining cleanup attempts. Only a
// re-read of the sketch can confirm that the pre-pick state was restored.
template<class Store>
bool rollback(Store& store, const std::vector<ObjectId>& fresh) noexcept {
    bool ok = true;
    for (size_t i = store.pointCount(); i; --i) {
        try { store.removePoint(i - 1); } catch (...) { ok = false; }
    }
    for (auto it = fresh.rbegin(); it != fresh.rend(); ++it) {
        try { store.removeIfPresent(*it); } catch (...) { ok = false; }
    }
    try { return store.restored() && ok; } catch (...) { return false; }
}

// The adapter owns the SDK interfaces and performs all host calls synchronously.
// A newly allocated point is registered before any property setters can fail.
template<class Store>
Result applyPlan(const Plan& plan, const DrawingObjectIdTracker& before, Store& store) {
    if (plan.discard.empty() && plan.supports.empty()) return {Outcome::empty};
    try {
        store.reserve(plan.supports.size());
        for (auto id : plan.supports) {
            store.addCenter(id, !before.contains(id));
        }
        for (auto id : plan.discard) store.remove(id);
        if (store.verify(plan)) return {Outcome::created, plan.supports.size()};
    } catch (...) {
        store.reportFailure();
    }
    const bool restored = rollback(store,plan.fresh);
    return {restored ? Outcome::rolledBack : Outcome::uncertain};
}
} // namespace kpt
