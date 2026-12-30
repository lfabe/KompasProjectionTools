#pragma once
#include "Batch.hpp"
#include <map>
#include <stdexcept>

namespace {
using namespace kpt;

struct FakeStore {
    enum class Failure { none, style, point, secondLink, erase, check, rollback };
    Failure failure = Failure::none;
    std::map<ObjectId, int> original{{1,1},{2,1},{3,7}};
    std::map<ObjectId, int> current = original;
    std::vector<ObjectId> created;
    std::vector<ObjectId> erased;
    std::vector<ObjectId> partners;
    bool exception = false;

    void reserve(size_t n) { created.reserve(n); }
    void reportFailure() noexcept { exception = true; }
    void addCenter(ObjectId support, bool fresh) {
        if (fresh) {
            current.at(support) = 6;
            if (failure == Failure::style) throw std::runtime_error("style");
        }
        const auto id = ObjectId(100 + created.size());
        created.push_back(id);
        current[id] = 7;
        if (failure == Failure::point || failure == Failure::rollback)
            throw std::runtime_error("point");
        if (failure == Failure::secondLink && created.size() == 2)
            throw std::runtime_error("constraint");
        partners.push_back(support);
    }
    bool verify(const Plan&) const { return failure != Failure::check; }
    void remove(ObjectId id) {
        if (failure == Failure::erase) throw std::runtime_error("discard");
        current.erase(id);
    }
    size_t pointCount() const { return created.size(); }
    void removePoint(size_t index) {
        if (failure == Failure::rollback) throw std::runtime_error("failed delete");
        removeIfPresent(created.at(index));
    }
    void removeIfPresent(ObjectId id) {
        erased.push_back(id);
        current.erase(id);
    }
    bool restored() const { return current == original; }
};

struct TestHistory {
    bool enabled=true, open=true;
    int entries=3, suspensions=0, closes=0;
    enum Fault { none, beforeClose, refusedClose, close, read } fault=none;
    bool IsEnableUndo() const { return enabled; }
    bool IsUndoContainer() const {
        if (fault==read) throw std::runtime_error("unconfirmed ownership");
        return open;
    }
    void SetEnableUndo(bool on) {
        if (!on) ++suspensions;
        enabled=on;
    }
    void SetUndoContainer(bool start) {
        ++closes;
        if (start || !open) throw std::runtime_error("not an owned history group");
        if (closes==1 && fault==beforeClose) throw std::runtime_error("before close");
        if (closes==1 && fault==refusedClose) return;
        open=false;
        if (enabled) ++entries;
        if (fault==close) throw std::runtime_error("close");
    }
};

void testBatches() {
    {
        TestHistory h;
        CHECK(closeOwnedHistory(&h));
        CHECK(h.enabled && !h.open);
        CHECK(h.suspensions==0 && h.entries==4);
        CHECK(!closeOwnedHistory(&h));
        CHECK(h.closes==1);
    }
    TestHistory unconfirmed;
    unconfirmed.fault=TestHistory::read;
    CHECK(!closeOwnedHistory(&unconfirmed));
    CHECK(unconfirmed.closes==0 && unconfirmed.open);
    for (auto fault:{TestHistory::beforeClose,TestHistory::refusedClose,TestHistory::close}) {
        TestHistory h;
        h.fault=fault;
        CHECK(!closeOwnedHistory(&h));
        CHECK(h.enabled && !h.open && h.suspensions==0);
        CHECK(h.closes==((fault==TestHistory::beforeClose || fault==TestHistory::refusedClose) ? 2 : 1));
    }
    for (auto first : {20,21}) {
        Matches candidates(3);
        candidates.add(first,[](size_t i) { return i==1; });
        candidates.add(19,[](size_t i) { return i==0; });
        CHECK(!candidates.ambiguous() && candidates.confirmed().size()==2);
        candidates.add(41-first,[](size_t i) { return i==1; });
        auto proven = candidates.confirmed();
        CHECK(candidates.ambiguous() && proven.size()==1 && proven.front().id==19);
        candidates.add(22,[](size_t i) { return i==1; });
        CHECK(candidates.confirmed().size()==1);
        candidates.add(23,[](size_t i) { return i==0 || i==2; });
        CHECK(candidates.confirmed().empty());
    }
    Matches unknown(1);
    unknown.add(1,[](size_t) { return false; });
    CHECK(unknown.ambiguous() && unknown.confirmed().empty());
    const Circle hole{{3., 4.}, 5.};
    const Circle concentric{{3., 4.}, 3.};
    const Source a{L"A", L"hole"}, b{L"B", L"hole"}, c{L"A", L"hole2"};
    const Source side{L"A", L"boundary"};
    const Sources all{a, b, c, side};
    {
        const std::vector<CenterBinding> remembered{{a,101,102},{b,103,104}};
        DrawingObjectIdTracker present;
        auto paired=[](ObjectId s,ObjectId p) { return p==s+1; };
        CHECK(!missingRestoredSource(remembered,{},present,paired));
        present.observe(101);
        present.observe(102);
        present.observe(103); // the second point has not been redone
        CHECK(!missingRestoredSource(remembered,{a},present,paired));
        present.observe(104);
        CHECK(!missingRestoredSource(remembered,{a,b},present,paired));
        CHECK(missingRestoredSource(remembered,{a},present,paired));
        CHECK(missingRestoredSource(remembered,{b},present,paired));
        CHECK(!missingRestoredSource(remembered,{},present,[](auto,auto){ return false; }));
    }
    std::vector<Edge> edges{{a,hole}, {b,hole}, {c,concentric}, {side,{}}};
    CHECK(!needsSavedSupports(edges,{}));
    CHECK(!needsSavedSupports(edges,{side}));
    CHECK(!needsSavedSupports({{a,hole}},{b,c,side}));
    CHECK(needsSavedSupports({{a,hole}},{a}));
    CHECK(needsSavedSupports(edges,{side,c}));
    DrawingObjectIdTracker before;
    for (auto id : {1,2,3}) before.observe(id);
    const std::vector<SavedSupport> saved{{1,hole,0},{2,concentric,3}};
    CHECK(prepare(edges, {}, saved) == Action::project);
    CHECK(!edges[0].existing && !edges[1].existing && !edges[2].existing);
    CHECK(prepare(edges, all, saved) == Action::ambiguous);
    CHECK(prepare(edges, {a,c}, saved) == Action::project);
    CHECK(edges[0].existing == 1 && !edges[0].center && !edges[1].existing);
    CHECK(edges[2].existing == 2 && edges[2].center == 3);

    const std::vector<Projection> matched{{11,1},{12,3},{13,0},{14,2}};
    auto batch = makePlan(edges, before, all, matched);
    CHECK(batch);
    CHECK(batch->supports == std::vector<ObjectId>({1,11}));
    CHECK(std::ranges::is_permutation(batch->discard, std::vector<ObjectId>({12,13,14})));
    CHECK(!makePlan(edges, before, {a,c,side}, matched));
    CHECK(!makePlan(edges, before, all, {{1,1}}));          // old ID
    CHECK(!makePlan(edges, before, all, {{11,1},{11,0}})); // duplicate event
    CHECK(!makePlan(edges, before, all, {{11,1},{12,1}})); // ambiguous origin
    CHECK(!makePlan(edges, before, all, {{99,42}}));
    CHECK(!makePlan(edges, before, all, {{12,3}}));       // partial face

    using Failure = FakeStore::Failure;
    for (auto f : {Failure::none, Failure::style, Failure::point, Failure::secondLink,
                   Failure::erase, Failure::check, Failure::rollback}) {
        FakeStore store;
        store.failure = f;
        for (auto id : batch->fresh) store.current[id] = 1;
        const auto result = applyPlan(*batch,before,store);
        for (auto id : store.erased) CHECK(!before.contains(id));
        CHECK(store.current.at(1) == 1 && store.current.at(2) == 1 && store.current.at(3) == 7);
        if (f == Failure::none) {
            CHECK(result.outcome == Outcome::created && result.count == 2);
            CHECK(store.current.at(11) == 6 && store.current.size() == 6);
            CHECK(store.partners == batch->supports);
        } else if (f == Failure::rollback) {
            CHECK(result.outcome == Outcome::uncertain && !store.restored());
            CHECK(store.erased.size() == batch->fresh.size());
        } else {
            CHECK(result.outcome == Outcome::rolledBack && store.restored());
            if (f == Failure::secondLink) {
                CHECK(store.exception && store.erased.at(0) == 101 && store.erased.at(1) == 100);
            }
        }
    }

    std::vector<Edge> single{{a,hole}};
    CHECK(prepare(single,{a},saved) == Action::reuse);
    auto reuse = makePlan(single,before,{a},{});
    CHECK(reuse && reuse->fresh.empty() && reuse->supports == std::vector<ObjectId>({1}));
    CHECK(prepare(single,{a},{{1,hole,3}}) == Action::alreadyLinked);
    const Source extra{L"",L"other"};
    const Circle another{{80,30},6};
    std::vector<Edge> partial{{a,hole},{extra,another}};
    CHECK(prepare(partial,{a},{{1,hole,3}}) == Action::project);
    CHECK(prepare(partial,{a,extra},{{1,hole,3},{2,another,0}}) == Action::reuse);
    CHECK(prepare(partial,{a,extra},{{1,hole,3},{2,another,4}}) == Action::alreadyLinked);
    std::reverse(partial.begin(),partial.end());
    CHECK(prepare(partial,{a},{{1,hole,3}}) == Action::project);
    CHECK(prepare(partial,{a,extra},{{1,hole,3},{2,another,0}}) == Action::reuse);
    CHECK(prepare(single,{a},{{1,hole,0},{2,hole,0}}) == Action::ambiguous);
    CHECK(prepare(single,{a},{}) == Action::project); // stale link after Undo
    single.push_back(single.front());
    CHECK(prepare(single,{a},{}) == Action::ambiguous);
    std::vector<Edge> empty{{side,{}}};
    CHECK(prepare(empty,{},{}) == Action::nothing);
    CHECK(coincident(hole,{{3.+1e-9,4.},5.}));
    CHECK(!coincident(hole,{{3.+1e-4,4.},5.}));
    CHECK(!coincident(hole,concentric));

    Plan four{{11,12,13,14},{15,16,17,18},{11,12,13,14,15,16,17,18}};
    FakeStore face;
    face.failure = Failure::secondLink;
    for (auto id : four.fresh) face.current[id] = 1;
    CHECK(applyPlan(four,before,face).outcome == Outcome::rolledBack);
    CHECK(face.restored() && face.created.size()==2 && face.erased.size()==10);
}
} // namespace
