#include "Kompas.hpp"
#include <stdexcept>

namespace kpt {
using namespace ksapi;
namespace {
Source identify(const SketchContext& ctx, const IModelObjectPtr& obj) {
    Source key;
    if (ctx.model->GetDocumentType() == ksDocumentAssembly) {
        auto part = obj->GetPart();
        if (!part) return {};
        if (part != ctx.model->GetTopPart()) {
            key.instance = ctx.model->GetObjectId(part, nullptr);
            if (key.instance.empty()) return {};
        }
    }
    key.edge = ctx.model->GetObjectId(obj, nullptr);
    return key;
}

std::optional<Edge> describe(const SketchContext& ctx, const IEdgePtr& edge, const SketchAxes& axes) {
    if (!edge) return {};
    auto curve = edge->GetMathCurve();
    if (!curve) return {};
    Edge e;
    e.source = identify(ctx, edge);
    if (e.source.edge.empty()) return {};
    const double lo = curve->GetParamMin(), hi = curve->GetParamMax();
    if (!std::isfinite(hi - lo) || hi <= lo) return {};

    const auto from = edge->GetPart();
    const auto to = ctx.sketch->GetPart();
    const bool assembly = ctx.model->GetDocumentType() == ksDocumentAssembly;
    if (assembly && (!from || !to)) return {};
    auto project = [&](double t, Point& p) {
        double x{}, y{}, z{};
        if (!curve->GetPoint(t,x,y,z)) return false;
        if (assembly && from != to && !to->TransformPoint(x,y,z,from)) return false;
        Point plane;
        if (!ctx.sketch->GetPointProjectionToXY(x,y,z,plane.x,plane.y)) return false;
        p=axes.local(plane);
        return finite(p);
    };
    e.circle = fullCircle(edge->IsCircle() && edge->IsPeriodic(),
                          curve->IsClosed(), lo, hi, project);
    for (size_t i = 0; i < e.samples.size(); ++i) {
        if (!project(std::lerp(lo,hi,double(i)/(e.samples.size()-1)), e.samples[i])) return {};
    }
#ifdef KPT_TRACE
    log("edge=",std::hash<std::wstring>{}(e.source.edge),
        " instance=",std::hash<std::wstring>{}(e.source.instance),
        " circular=",bool(e.circle)," x=",e.samples.front().x," y=",e.samples.front().y);
#endif
    return e;
}

bool usableSupport(const SketchContext& ctx, const IDrawingObjectPtr& obj) {
    const auto kind = obj->GetDrawingObjectType();
    if ((kind != ksDrCircle && kind != ksDrSpecialCurve) ||
        !ctx.projectionEvidence(obj)) return false;
    // A user-defined, fixed primitive can also be fully defined.
    for (auto& rule : obj->GetConstraints()) {
        if (rule && rule->GetConstraintType() == ksCFixedPoint) return false;
    }
    return true;
}
} // namespace

Sources linkedEdges(const SketchContext& ctx) {
    Sources keys;
    for (const auto& obj : ctx.sketch->GetLinks()) {
        if (!obj || !obj->IsValid() || !IEdgePtr(obj)) continue;
        auto key = identify(ctx,obj);
        if (!key.edge.empty()) keys.insert(std::move(key));
    }
    return keys;
}

std::optional<Circle> projectedCircle(const IDrawingObjectPtr& object) {
    auto c = object->GetCurve2D();
    if (!c) return {};
    const auto kind = c->GetCurveType();
    return fullCircle(kind == ksArc || (kind == ksTrimmedCurve && c->GetBaseCurveType() == ksArc),
        c->IsClosed(),c->GetParamMin(),c->GetParamMax(),
        [&](double t, Point& p) { return c->PointOn(t,p.x,p.y); });
}

ObjectId linkedCenter(const IDrawingObjectPtr& support) {
    for (const auto& rule : support->GetConstraints()) {
        if (!rule || !rule->IsValid() || rule->GetConstraintType() != ksCMergePoints ||
            rule->GetIndex() != 0 || rule->GetPartnerIndex() != 0) continue;
        for (const auto& partner : rule->GetPartners()) {
            if (partner && partner->GetDrawingObjectType() == ksDrPoint && partner->IsValid())
                return partner->GetId();
        }
    }
    return 0;
}

bool sameShape(const IDrawingObjectPtr& obj, const Edge& edge) {
    if (edge.circle) {
        const auto projected = projectedCircle(obj);
        return projected && coincident(*edge.circle,*projected);
    }
    if (obj->GetDrawingObjectType() == ksDrPoint) {
        IPointPtr point(obj);
        if (!point) return false;
        const Point position{point->GetX(), point->GetY()};
        for (const auto& sample : edge.samples)
            if (!(distance(sample,position) <= matchTolerance)) return false;
        return true;
    }
    auto c = obj->GetCurve2D();
    if (!c) return false;
    for (const auto& sample : edge.samples) {
        double d = c->GetDistanceToPoint(sample.x,sample.y);
        if (!std::isfinite(d) || std::abs(d) > matchTolerance) return false;
    }
    return true;
}

DrawingObjectIdTracker snapshot(const SketchContext& ctx) {
    DrawingObjectIdTracker result;
    for (auto& obj : ctx.drawing->GetObjects({ksAllObj})) {
        if (!obj || !result.observe(obj->GetId())) throw std::runtime_error("unreliable object list");
    }
    return result;
}

void Pick::observe(ObjectId id) {
    if (container && !before.contains(id) && detected.observe(id)) candidates.push_back(id);
}

void Pick::observeAll(const SketchContext& ctx) {
    for (const auto& obj : ctx.drawing->GetObjects({ksAllObj}))
        if (obj) observe(obj->GetId());
}

Action Pick::begin(const SketchContext& ctx, const IModelObjectPtr& source) {
    if (container || ctx.sketchDoc->IsUndoContainer() || !ctx.sketchDoc->IsEnableUndo())
        return Action::ambiguous;
    std::vector<IEdgePtr> selected;
    if (IEdgePtr e{source}) {
        selected.push_back(e);
    } else if (IFacePtr face{source}) {
        for (auto& loop : face->GetLoops()) {
            if (!loop) return Action::ambiguous;
            auto group = loop->GetEdges();
            selected.insert(selected.end(),group.begin(),group.end());
        }
    }
    edges.clear();
    before.clear();
    detected.clear();
    candidates.clear();
    if (selected.empty()) return Action::nothing;
    Point origin;
    const double angle=ctx.sketch->GetAngle();
    if (!ctx.sketch->GetLocation(origin.x,origin.y) || !finite(origin) || !std::isfinite(angle)) {
        log("unavailable sketch axes");
        return Action::ambiguous;
    }
    const bool left=ctx.sketch->IsLeftHandedCS();
    const SketchAxes axes(origin,angle,left);
    if (angle!=0. || left || origin.x!=0. || origin.y!=0.)
        log("sketch angle=",angle," shifted=",origin.x!=0. || origin.y!=0.," left=",left);
    edges.reserve(selected.size());
    Sources seen;
    size_t circles = 0;
    for (const auto& edge : selected) {
        auto e = describe(ctx,edge,axes);
        if (!e) return Action::ambiguous;
        // A seam can occur twice on the same face.
        if (!seen.insert(e->source).second) continue;
        if (e->circle) ++circles;
        edges.push_back(std::move(*e));
    }
    if (!circles) return Action::nothing;

    const auto links = linkedEdges(ctx);
    const bool inspectSupports = needsSavedSupports(edges,links);
    std::vector<SavedSupport> saved;
    for (const auto& obj : ctx.drawing->GetObjects({ksAllObj})) {
        // Snapshot every ID for ownership checks even when none of the
        // selected edges can have a prior projection.
        if (!obj || !before.observe(obj->GetId())) return Action::ambiguous;
        if (!inspectSupports || !usableSupport(ctx,obj)) continue;
        if (auto c = projectedCircle(obj)) {
            saved.push_back({obj->GetId(),*c,linkedCenter(obj),obj->GetStyle(),obj->GetLayerNumber()});
        }
    }
    auto action = prepare(edges,links,saved);
    log("edges=",edges.size()," circles=",circles," links=",links.size(),
        " prior=",saved.size()," action=",static_cast<int>(action));
    if ((action == Action::project || action == Action::reuse) && !container.open(ctx))
        return Action::ambiguous;
    return action;
}
} // namespace kpt
