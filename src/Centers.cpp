#include "Kompas.hpp"
#include <stdexcept>

namespace kpt {
using namespace ksapi;

bool History::valid() const {
    return document && document->IsUndoContainer() && document->IsEnableUndo();
}

bool History::open(const SketchContext& ctx) {
    if (document || ctx.sketchDoc->IsUndoContainer() || !ctx.sketchDoc->IsEnableUndo())
        return false;
    // Retain the document before calling the setter. If it opens the group
    // and then throws, cancellation can still close our own container.
    document = ctx.sketchDoc;
    document->SetUndoContainer(true);
    if (valid()) return true;
    close();
    return false;
}

bool History::close() noexcept {
    if (!document) return true;
    auto current = document;
    document = nullptr;
    const bool closed = closeOwnedHistory(current);
    log("closed history=",closed);
    return closed;
}

bool Pick::end() noexcept {
    generation = 0;
    return container.close();
}

namespace {
void require(bool ok,const char* reason) {
    if (!ok) throw std::runtime_error(reason);
}

// A fault is enabled only by an explicit, separate Debug build and fires once
// per load. It does not depend on files or environment settings of the user.
#if defined(KPT_TRACE) && defined(KPT_TEST_FAILURE)
void failOnce(int point) {
    static bool fired = false;
    if (point == KPT_TEST_FAILURE && !std::exchange(fired,true))
        throw std::runtime_error("intentional QA failure");
}
#else
constexpr void failOnce(int) noexcept {}
#endif

class Edit {
    struct Added {
        ObjectId support;
        IPointPtr point;
        Circle circle;
    };
    std::vector<Added> points;
    const SketchContext& ctx;
    Pick& pick;
    const std::function<bool()>& canWrite;
    void check() const {
        require(canWrite() && pick.container.valid(), "lost pick authority");
    }
    IDrawingObjectPtr get(ObjectId id) const {
        auto obj = ctx.sketchDoc->GetObjectById(id);
        require(obj && obj->IsValid() && obj->GetId()==id, "invalid drawing ID");
        return obj;
    }
    void removeNew(const IDrawingObjectPtr& obj) const {
        check();
        require(obj && obj->GetId()>0 && !pick.before.contains(obj->GetId()), "unowned ID");
        require(obj->Delete(),"delete");
    }
public:
    Edit(const SketchContext& context,Pick& transaction,const std::function<bool()>& guard)
        : ctx(context), pick(transaction), canWrite(guard) {}
    void reserve(size_t n) { points.reserve(n); }
    size_t pointCount() const noexcept { return points.size(); }
    void addCenter(ObjectId id, bool fresh) {
        check();
        auto support = get(id);
        auto circle = projectedCircle(support);
        require(circle && !linkedCenter(support), "invalid or already linked support");
        if (fresh) {
            failOnce(1);
            support->SetStyle(ksCSConstruction);
            require(support->Update() && support->GetStyle() == ksCSConstruction, "construction style");
        }

        check();
        auto collection = ctx.drawing->GetPoints();
        require(bool(collection),"point collection");
        auto point = collection->Add();
        require(bool(point),"new point");
        points.push_back({id,point,*circle});
        point->SetX(circle->center.x);
        point->SetY(circle->center.y);
        point->SetStyle(ksAsteriskPoint);
        require(point->Update() && point->GetId()>0 && point->GetStyle()==ksAsteriskPoint,
                "point update");
        failOnce(3);

        check();
        auto rule = point->NewConstraint();
        require(bool(rule),"new constraint");
        rule->SetConstraintType(ksCMergePoints);
        rule->SetIndex(0);
        rule->SetPartners({support});
        rule->SetPartnerIndex(0);
        if (points.size()==2) failOnce(2);
        require(rule->Create() && rule->IsValid() && linkedCenter(support)==point->GetId(),
                "center coincidence");
#ifdef KPT_TRACE
        log("support=",id," point=",point->GetId()," xy=",point->GetX(),",",point->GetY());
#endif
    }
    void remove(ObjectId id) const { removeNew(get(id)); }
    void removePoint(size_t i) const {
        const auto& p = points.at(i).point;
        // A failed Update may leave an uncommitted object without an ID.
        if (p && p->IsValid()) removeNew(p);
    }
    void removeIfPresent(ObjectId id) const {
        check();
        auto obj = ctx.sketchDoc->GetObjectById(id);
        if (obj && obj->IsValid()) {
            require(obj->GetId()==id,"changed projection ID");
            removeNew(obj);
        }
    }
    void reportFailure() const noexcept {
        try { throw; }
        catch (const std::exception& ex) { log("build failed: ",ex.what()); }
        catch (...) { log("build failed: SDK exception"); }
    }
    bool unchanged(bool includeLinks) const {
        check();
        for (auto& e : pick.edges) {
            if (!e.existing) continue;
            auto obj = get(e.existing);
            if (!sameShape(obj,e) || obj->GetStyle()!=e.style || obj->GetLayerNumber()!=e.layer ||
                ((includeLinks || e.center) && linkedCenter(obj)!=e.center)) return false;
        }
        return true;
    }
    bool restored() const { return unchanged(true) && snapshot(ctx) == pick.before; }
    bool verify(const Plan& plan) {
        check();
        auto expected = pick.before;
        for (auto id : plan.supports) {
            if (!pick.before.contains(id)) {
                if (get(id)->GetStyle()!=ksCSConstruction || !expected.observe(id)) return false;
            }
        }
        for (auto& added : points) {
            auto p = added.point;
            if (!p || !p->IsValid() || !expected.observe(p->GetId()) ||
                p->GetStyle() != ksAsteriskPoint ||
                !(distance({p->GetX(),p->GetY()},added.circle.center) <= matchTolerance) ||
                linkedCenter(get(added.support)) != p->GetId()) return false;
        }
        const auto links = linkedEdges(ctx);
        for (const auto& e : pick.edges) {
            if (e.circle && !links.contains(e.source)) return false;
        }
        if (!unchanged(false) || snapshot(ctx) != expected) return false;
        // makePlan and applyPlan preserve source order, skipping circles
        // that already had a point. Record only pairs created by this pick.
        std::vector<CenterBinding> verified;
        verified.reserve(points.size());
        for (const auto& e : pick.edges) {
            if (!e.circle || e.center) continue;
            const auto& added=points.at(verified.size());
            verified.push_back({e.source,added.support,added.point->GetId()});
        }
        if (verified.size()!=points.size()) return false;
        // Any allocation failure must remain inside applyPlan's rollback scope.
        pick.bindings.reserve(pick.bindings.size()+verified.size());
        for (auto& item : verified) pick.bindings.push_back(std::move(item));
        return true;
    }
};
} // namespace

Result Pick::commit(const SketchContext& ctx,const std::function<bool()>& canWrite) {
    if (!container.valid() || !canWrite()) return {Outcome::uncertain};
    observeAll(ctx); // Include creations that did not generate a drawing or paint notification.
    const auto links = linkedEdges(ctx);
    Matches matches(edges.size());
    bool uncertain = false;
    for (ObjectId id : candidates) {
        const auto obj = ctx.sketchDoc->GetObjectById(id);
        if (!obj || !obj->IsValid()) continue;
        if (obj->GetId()!=id || before.contains(id) || obj->IsTemp() ||
            !ctx.projectionEvidence(obj)) {
            uncertain = true;
            continue;
        }
        const auto shape = projectedCircle(obj);
        matches.add(id,[&](size_t i) {
            const auto& e = edges[i];
            if (!links.contains(e.source)) return false;
            return e.circle ? (shape && coincident(*shape,*e.circle)) : (!shape && sameShape(obj,e));
        });
    }
    uncertain = uncertain || matches.ambiguous();
    const auto matched = matches.confirmed();
    Edit edit(ctx,*this,canWrite);
    const auto plan = makePlan(edges,before,links,matched);
    if (!plan || uncertain || !edit.unchanged(true)) {
        if (!uncertain && matched.empty() && edit.restored()) return {Outcome::empty};
        // KOMPAS supplied a partial result. Only validated projections can be removed.
        std::vector<ObjectId> proven;
        for (auto& m : matched) proven.push_back(m.id);
        bool ok = rollback(edit,proven);
        log("partial result proven=",matched.size()," observed=",candidates.size()," rollback=",ok);
        return {ok && !uncertain ? Outcome::rolledBack : Outcome::uncertain};
    }
    const auto result = applyPlan(*plan,before,edit);
    log("built=",result.count," fresh=",plan->fresh.size()," discarded=",plan->discard.size(),
        " result=",static_cast<int>(result.outcome));
    return result;
}

bool Pick::missingSource(const SketchContext& ctx) const {
    if (bindings.empty()) return false;
    return missingRestoredSource(bindings,linkedEdges(ctx),snapshot(ctx),
        [&](ObjectId support, ObjectId point) {
            auto curve=ctx.sketchDoc->GetObjectById(support);
            return curve && curve->IsValid() && curve->GetId()==support && linkedCenter(curve)==point;
        });
}
} // namespace kpt
