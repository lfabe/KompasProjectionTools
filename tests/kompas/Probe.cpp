// Test-only RTW. No toolbar, no subscriptions, no edits in the active sketch.
// The script provides a disposable, invisible model in its own fixture directory.
#include "Kompas.hpp"
#include <stdexcept>
#include <string>
#include <sstream>

namespace {
using namespace ksapi;
using namespace kpt;
namespace fs = std::filesystem;

IApplication* app = nullptr;
std::ostringstream report;
DrawingObjectIdTracker returnedIds;

void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

IKompasDocument3DPtr fixture(const fs::path& path) {
    auto docs = app->GetDocuments();
    for (int i=0; i<docs->GetCount(); ++i) {
        IKompasDocument3DPtr model(docs->GetItem(i));
        if (!model || model->IsVisible() || model->IsReadOnly()) continue;
        auto file = fs::path(model->GetFullPath());
        if (!file.empty() && fs::exists(file) && fs::equivalent(file,path)) return model;
    }
    return {};
}

IModelObjectPtr select(const IPartPtr& part, bool pickFace, double radius=4.) {
    IModelContainerPtr models(part);
    check(bool(models),"no solid container");
    IFeaturePtr ext(models->GetExtrusions()->GetExtrusion(0));
    check(bool(ext),"no extrusion");
    if (pickFace) {
        for (auto& item : ext->GetModelObjects({o3d_face})) {
            IFacePtr face(item);
            if (!face || !face->IsPlanar() || face->GetLoops().size() < 2) continue;
            for (auto& loop : face->GetLoops()) {
                for (auto& e : loop->GetEdges()) {
                    if (!e->IsCircle() || !e->IsPeriodic()) continue;
                    double x{},y{},z{};
                    if (e->GetMathCurve()->GetCentre(x,y,z) && z > 9.) return face;
                }
            }
        }
    } else {
        for (auto& item : ext->GetModelObjects({o3d_edge})) {
            IEdgePtr edge(item);
            if (!edge || !edge->IsCircle() || !edge->IsPeriodic()) continue;
            auto c = edge->GetMathCurve();
            double x{},y{},z{};
            if (c && c->GetCentre(x,y,z) && (c->GetRadius() > 13. ||
                 (z > 9. && std::abs(c->GetRadius()-radius)<1e-6))) return edge;
        }
    }
    throw std::runtime_error("no source");
}

Result project(SketchContext& ctx, const IModelObjectPtr& source) {
    Pick pick;
    auto action = pick.begin(ctx,source);
    check(action != Action::ambiguous,"ambiguous pick");
    if (action == Action::nothing || action == Action::alreadyLinked) {
        check(!pick.container,"unexpected history on ignored pick");
        return {Outcome::empty};
    }
    report << "action=" << int(action) << " edges=" << pick.edges.size();
    if (action == Action::project) {
        auto returned = ctx.sketch->AddProjectionOf(source);
        report << " native=" << returned.size();
        for (auto& obj : returned) {
            if (!obj) continue;
            returnedIds.observe(obj->GetId());
            pick.observe(obj->GetId());
            pick.observe(obj->GetId());
        }
        pick.observeAll(ctx);
        report << " found=" << pick.candidates.size() << " links=" << linkedEdges(ctx).size();
        for (size_t n=0; n<returned.size() && n<4; ++n) {
            if (auto o=returned[n])
                report << " [" << int(o->GetDrawingObjectType()) << "," << o->GetStyle()
                       << "," << int(o->GetConstraintsState()) << "," << o->IsTemp() << "]";
        }
        check(!returned.empty(),"empty SDK projection");
    }
    auto result = pick.commit(ctx,[] { return true; });
    check(pick.end() && ctx.sketchDoc->IsEnableUndo(),"unclosed or disabled history");
    check(pick.bindings.size()==result.count && !pick.missingSource(ctx),"association evidence");
    report << " result=" << int(result.outcome) << " added=" << result.count << "\n";
    return result;
}

// The production session reuses one Pick for a series of individual edges.
// Exercise that path separately from one AddProjectionOf call on the face.
void sequentialGrid(SketchContext& ctx, const IPartPtr& root) {
    IFacePtr face(select(root,true));
    check(bool(face),"grid face");
    std::vector<IEdgePtr> holes;
    for (auto& loop : face->GetLoops()) {
        for (auto& e : loop->GetEdges())
            if (e && e->IsCircle() && e->IsPeriodic()) holes.push_back(e);
    }
    check(holes.size()==240 && snapshot(ctx).size()==0,"expected empty grid sketch");
    using Clock = std::chrono::steady_clock;
    Pick pick;
    std::vector<double> times;
    for (const auto& edge : holes) {
        const auto start=Clock::now();
        check(pick.begin(ctx,edge)==Action::project,"unused circular edge");
        auto result=ctx.sketch->AddProjectionOf(edge);
        check(result.size()==1 && result.front(),"one native circle");
        const auto id=result.front()->GetId();
        check(returnedIds.observe(id),"unique grid support");
        pick.observe(id);
        pick.observe(id);
        pick.observeAll(ctx);
        auto created=pick.commit(ctx,[] { return true; });
        check(pick.end() && created.outcome==Outcome::created && created.count==1,
              "one center per edge");
        times.push_back(std::chrono::duration<double,std::milli>(Clock::now()-start).count());
        const auto n=times.size();
        check(pick.bindings.size()==n && pick.bindings.back().support==id,
              "one verified binding per edge");
        const auto saved=snapshot(ctx);
        check(saved.size()==2*n && pick.begin(ctx,edge)==Action::alreadyLinked &&
              !pick.container && !ctx.sketchDoc->IsUndoContainer() && snapshot(ctx)==saved,
              "repeated edge must not edit the sketch or open a group");
        if (n%40==0) {
            std::array<double,40> sample;
            std::copy_n(times.end()-40,40,sample.begin());
            std::sort(sample.begin(),sample.end());
            report << "edges " << n-39 << "-" << n << " median_ms=" << (sample[19]+sample[20])/2
                   << " max_ms=" << sample.back() << "\n";
        }
    }
    const auto saved=snapshot(ctx);
    check(pick.begin(ctx,face)==Action::alreadyLinked && !pick.container &&
          !ctx.sketchDoc->IsUndoContainer() && ctx.sketchDoc->IsEnableUndo() &&
          snapshot(ctx)==saved && !pick.missingSource(ctx),"whole grid already linked");
    report << "individual=" << times.size() << " repeated=" << times.size() << " face=unchanged\n";
}

void exercise(SketchContext& ctx, const std::string& which) {
    auto root = ctx.model->GetTopPart();
    returnedIds.clear();
    ctx.directProjections = &returnedIds;
    if (!ctx.sketchDoc->IsEnableUndo()) ctx.sketchDoc->SetEnableUndo(true);
    report << "undo=" << ctx.sketchDoc->IsEnableUndo()
           << " container=" << ctx.sketchDoc->IsUndoContainer()
           << " baseline=" << snapshot(ctx).size() << "\n";
    if (which.starts_with("side-")) {
        IFacePtr face(ctx.sketch->GetPlane());
        check(face && face->GetLoops().size()==4,"three-hole side face");
        double x{},y{};
        check(ctx.sketch->GetLocation(x,y),"side sketch placement");
        report << "sketch angle=" << ctx.sketch->GetAngle() << " origin=" << x << "," << y
               << " left=" << ctx.sketch->IsLeftHandedCS() << "\n";
        if (which=="side-prior") {
            const auto normal=ctx.sketch->AddProjectionOf(face);
            check(normal.size()==7,"normal face projection");
            for (const auto& item : normal) {
                check(item && item->GetStyle()==ksCSNormal,"normal style");
                returnedIds.observe(item->GetId());
            }
        }
        if (which=="side-edge") {
            IEdgePtr source;
            for (const auto& loop : face->GetLoops())
                for (const auto& edge : loop->GetEdges())
                    if (edge->IsCircle() && std::abs(edge->GetMathCurve()->GetRadius()-7.)<1e-7)
                        source=edge;
            check(source && project(ctx,source).count==1,"side edge center");
            check(project(ctx,source).outcome==Outcome::empty,"repeated side edge");
        }
        check(project(ctx,face).count==(which=="side-edge" ? 2u : 3u),"side face centers");
        auto saved=snapshot(ctx);
        check(project(ctx,face).outcome==Outcome::empty && snapshot(ctx)==saved,
              "no duplicate side projections");
        return;
    }
    if (which=="grid-edges") {
        sequentialGrid(ctx,root);
        return;
    }
    if (which=="foreign" || which=="ambiguous") {
        auto source = select(root,true);
        Pick pick;
        check(pick.begin(ctx,source)==Action::project,"source acceptance");
        auto batch = ctx.sketch->AddProjectionOf(source);
        for (auto& o : batch) if (o) returnedIds.observe(o->GetId());
        IDrawingObjectPtr foreign;
        if (which=="ambiguous") {
            auto circle = ctx.drawing->GetCircles()->Add();
            circle->SetXc(26.); circle->SetYc(18.); circle->SetRadius(4.);
            circle->SetStyle(ksCSNormal);
            check(circle->Update(),"foreign circle");
            foreign = circle;
            // Deliberately supply false evidence. Even if two candidates are
            // equally qualified, neither may be selected by enumeration order.
            returnedIds.observe(foreign->GetId());
        } else {
            auto pt = ctx.drawing->GetPoints()->Add();
            pt->SetX(26.); pt->SetY(18.); pt->SetStyle(ksAsteriskPoint);
            check(pt->Update(),"foreign point");
            foreign = pt;
        }
        auto id = foreign->GetId();
        pick.observeAll(ctx);
        check(pick.commit(ctx,[] {return true;}).outcome==Outcome::uncertain,
              "unverified write must be refused");
        check(pick.end(),"close foreign pick");
        auto after = snapshot(ctx);
        check(after.size()==(which=="ambiguous" ? 2u : 1u) &&
              after.contains(id) && foreign->GetConstraints().empty(),"foreign object must be preserved");
        report << "unidentified objects preserved=" << after.size() << "\n";
        return;
    }
    if (which=="pair" || which=="overlap" || which=="rotated") {
        for (int i=0;i<2;++i) {
            auto target = select(root->GetParts()->GetPart(i),false);
            check(project(ctx,target).count==1,"instance center");
            if (which=="overlap" && i==1) {
                auto saved = snapshot(ctx);
                Pick repeat;
                auto a = repeat.begin(ctx,target);
                check((a==Action::alreadyLinked || a==Action::ambiguous) && saved==snapshot(ctx),
                      "ambiguous repeat must be harmless");
            } else check(project(ctx,target).outcome==Outcome::empty,"instance repeat");
        }
        return;
    }
    if (which=="plate") {
        auto source = select(root,true);
        auto saved = snapshot(ctx);
        ctx.sketchDoc->SetUndoContainer(true);
        try {
            Pick other;
            check(other.begin(ctx,source)==Action::ambiguous && other.end() &&
                  ctx.sketchDoc->IsUndoContainer() && snapshot(ctx)==saved,"borrowed history");
        } catch (...) {
            ctx.sketchDoc->SetUndoContainer(false);
            throw;
        }
        ctx.sketchDoc->SetUndoContainer(false);
        report << "unrelated undo container preserved\n";
    }
    if (which=="slot") {
        IModelContainerPtr models(root);
        IFeaturePtr ext(models->GetExtrusions()->GetExtrusion(0));
        const auto initial = snapshot(ctx);
        int rejected = 0;
        for (auto& obj : ext->GetModelObjects({o3d_edge,o3d_vertex})) {
            IEdgePtr e(obj);
            if (e && e->IsCircle() && e->IsPeriodic()) continue;
            check(project(ctx,obj).outcome==Outcome::empty,"non-circular source");
            ++rejected;
        }
        check(rejected>=20 && initial==snapshot(ctx) && !ctx.sketchDoc->IsUndoContainer(),
              "invalid selection changed the sketch");
        report << "negative picks=" << rejected << "\n";
    }
    if (which=="sequence") {
        auto normal = ctx.sketch->AddProjectionOf(select(root,false,7.));
        check(normal.size()==1 && normal[0]->GetStyle()==ksCSNormal,"ordinary projection");
        returnedIds.observe(normal[0]->GetId());
        auto first = select(root,false);
        check(project(ctx,first).count==1,"first hole");
        check(project(ctx,first).outcome==Outcome::empty,"same hole twice");
        auto face = select(root,true);
        check(project(ctx,face).count==3,"remaining holes");
        check(project(ctx,face).outcome==Outcome::empty,"second face pick");
        check(normal[0]->GetStyle()==ksCSNormal,"style of the prior projection");
        return;
    }
    const bool single = which=="inclined" || which=="reuse" || which=="reverse";
    auto target = select(root,!single);
    if (which=="reuse") {
        auto prior = ctx.sketch->AddProjectionOf(target);
        check(prior.size()==1 && prior[0]->GetStyle()==ksCSNormal,"reused native circle");
        returnedIds.observe(prior[0]->GetId());
    }
    if (which=="mixed") {
        // This specific fixture has exactly four pre-verified projected circles
        // (one ordinary and three auxiliary), each with a center coincidence.
        for (auto& obj : ctx.drawing->GetObjects({ksDrCircle,ksDrSpecialCurve}))
            if (obj && linkedCenter(obj)) returnedIds.observe(obj->GetId());
        check(returnedIds.size()==4,"four pre-verified supports");
    }
    auto count = which=="grid" ? 240u : (which=="slot" || which=="reuse" || which=="reverse" ? 1u :
                (which=="inclined" || which=="mixed" ? 0u : 4u));
    if (which=="fault") {
        auto normal = ctx.sketch->AddProjectionOf(select(root,false,7.));
        check(normal.size()==1 && normal[0]->GetStyle()==ksCSNormal,"original native projection");
        returnedIds.observe(normal[0]->GetId());
        auto initial = snapshot(ctx);
        check(initial.size()==4,"a segment, a user circle, a point and the projection");
        check(project(ctx,target).outcome == Outcome::rolledBack,"expected rollback");
        check(initial==snapshot(ctx) && !ctx.sketchDoc->IsUndoContainer(),"rollback did not restore");
        check(normal[0]->GetStyle()==ksCSNormal && !linkedCenter(normal[0]),"prior support changed");
        report << "restored objects=" << initial.size() << " prior style=" << normal[0]->GetStyle() << "\n";
    }
    auto result = project(ctx,target);
    check(result.count==count && result.outcome==(count ? Outcome::created : Outcome::empty),
          "unexpected centers");
    auto beforeRepeat = snapshot(ctx);
    if (which=="reverse") {
        auto returned = ctx.sketch->AddProjectionOf(target);
        check(beforeRepeat==snapshot(ctx),"native projection duplicated support");
        for (const auto& obj : returned)
            check(obj->GetStyle()==ksCSConstruction,"native projection replaced support style");
    }
    check(project(ctx,target).outcome == Outcome::empty,"repeat should be empty");
    check(beforeRepeat==snapshot(ctx),"repeat changed drawing");
}

void execute(const fs::path& folder, const std::string& which) {
    const auto path = folder / ((which=="pair" || which=="overlap" || which=="rotated")
                                ? "Input.a3d" : "Input.m3d");
    check(fs::is_regular_file(path) && !fs::is_symlink(path),"missing disposable input");
    SketchContext ctx;
    ctx.model = fixture(path);
    check(bool(ctx.model),"no hidden test model");
    auto root = ctx.model->GetTopPart();
    IModelContainerPtr models(root);
    auto sketches = models->GetSketchs();
    if (which=="existing" || which=="mixed" || which=="fault" || which.starts_with("side-")) {
        ctx.sketch = sketches->GetSketch(1);
    } else {
        ctx.sketch = sketches->Add();
        check(bool(ctx.sketch),"no test sketch");
        ctx.sketch->SetPlane(root->GetDefaultObject(o3d_planeXOY));
        check(ctx.sketch->Update(),"sketch update");
    }
    check(bool(ctx.sketch),"missing target");
    ctx.sketchDoc = ctx.sketch->BeginEdit(false);
    check(bool(ctx.sketchDoc),"begin edit");
    try {
        ctx.drawing = ctx.sketchDoc->GetViewsAndLayersManager()->GetViews()->GetActiveView();
        check(bool(ctx.drawing),"drawing");
        exercise(ctx,which);
    } catch (...) {
        ctx.sketch->EndEdit();
        throw;
    }
    check(ctx.sketch->EndEdit(),"end edit");
}

void run(unsigned int id, ksRunCommandModeEnum) noexcept {
    if (id!=1 || !app) return;
    try {
        const auto tests = fs::canonical(fs::path(__FILE__).parent_path().parent_path().parent_path()
                                       /"out"/"fixtures");
        std::string name, which;
        std::ifstream control(tests/"probe-input.txt");
        if (!(control >> name >> which) || !name.starts_with("native-") ||
            name.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789-_") != std::string::npos) return;
        auto folder = fs::canonical(tests/name);
        if (folder.parent_path()!=tests || fs::exists(folder/"result.txt")) return;
        report.str("");
        report.clear();
        try {
            execute(folder,which);
            report << "PASS\n";
        } catch (const std::exception& e) {
            report << "FAIL " << e.what() << "\n";
        } catch (...) {
            report << "FAIL SDK exception\n";
        }
        std::ofstream(folder/"result.txt") << report.str();
    } catch (...) {}
}
} // namespace

APP_EXP_FUNC(bool) LoadKompasLibrary(ksapi::IApplication& host,
                                     ksapi::IKompasLibraryActions& actions) {
    app = &host;
    try { actions.AddRunCommandHandler(run); return true; }
    catch (...) { app=nullptr; return false; }
}
APP_EXP_FUNC(void) UnloadKompasLibrary() { app=nullptr; }
