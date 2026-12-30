#include "Projection.hpp"
#include <iostream>
#include <numbers>
#include <stdexcept>

#define CHECK(expr) do { if (!(expr)) throw std::runtime_error(#expr); } while(false)
#include "BatchTests.hpp"

int main() try {
    using namespace kpt;
    testBatches();
    CHECK(UsesIndependentPropertyManager(PlanSketchInteraction()));
    CHECK(UsesNativeKompasProjectionCommands(PlanSketchInteraction()));
    CHECK(modeFromButton(101) == Mode::project);
    CHECK(modeFromButton(102) == Mode::intersect);
    CHECK(modeFromButton(103) == Mode::centers);
    CHECK(!modeFromButton(0) && !modeFromButton(104));
    CHECK(nativeCommand(Mode::project) == 10107);
    CHECK(nativeCommand(Mode::intersect) == 10223);
    CHECK(nativeCommand(Mode::centers) == 10107);

    CommandState state;
    CHECK(state.request(Mode::project) == 10107);
    CHECK(state.pending() && !state.canBuild(state.generation()));
    state.activated(10107);
    CHECK(state.request(Mode::centers) == 0);
    auto token = state.generation();
    CHECK(state.canBuild(token));
    CHECK(state.request(Mode::centers) == 0 && state.canBuild(token));
    state.invalidatePick();
    CHECK(!state.canBuild(token));
    token = state.generation();
    CHECK(state.request(Mode::intersect) == 10223);
    CHECK(!state.canBuild(token));
    state.deactivated(10107);
    CHECK(state.pending() && !state.betweenProcesses());
    state.activated(10223);
    CHECK(state.mode() == Mode::intersect && !state.canBuild(state.generation()));
    state.deactivated(10223);
    CHECK(state.betweenProcesses());
    state.activated(10107);
    CHECK(state.mode()==Mode::project && !state.betweenProcesses());
    CHECK(state.request(Mode::centers) == 0 && !state.canBuild(token));
    CHECK(state.canBuild(state.generation()));
    CHECK(state.stop() && !state.stop());
    state.activated(10107);
    CHECK(!state.canBuild(state.generation()) && !state.process());
    CHECK(!state.request(Mode::centers));

    CommandState switching;
    CHECK(switching.request(Mode::intersect)==10223);
    switching.activated(10223);
    const auto old = switching.generation();
    CHECK(switching.request(Mode::centers)==10107);
    switching.activated(10223);
    CHECK(switching.pending() && !switching.canBuild(switching.generation()));
    CHECK(!switching.request(Mode::project) && switching.mode()==Mode::centers);
    switching.activated(10107);
    switching.deactivated(10223);  // late event from previous native command
    CHECK(!switching.canBuild(old) && switching.canBuild(switching.generation()));
    auto active = switching.generation();
    switching.activated(10107);
    CHECK(switching.canBuild(active));
    switching.deactivated(10107);
    CHECK(switching.betweenProcesses() && !switching.canBuild(active));
    switching.activated(10223);
    CHECK(switching.mode()==Mode::intersect && !switching.canBuild(active));
    CHECK(switching.request(Mode::centers)==10107 && switching.stop());
    switching.activated(10107);
    CHECK(!switching.process() && !switching.pending() && !switching.canBuild(switching.generation()));

    DrawingObjectIdTracker tracker;
    CHECK(!tracker.observe(0));
    CHECK(tracker.observe(1));
    CHECK(tracker.observe(4294967297LL));
    CHECK(!tracker.observe(4294967297LL));
    CHECK(!tracker.observe(1));
    tracker.clear();
    CHECK(tracker.observe(1));

    // Reference coordinates taken from native projections on a YOZ face.
    CHECK(distance(SketchAxes({},180.,false).local({24.,0.}),{-24.,0.}) < 1e-9);
    CHECK(distance(SketchAxes({6.,8.},90.,false).local({24.,0.}),{-8.,-18.}) < 1e-9);
    CHECK(distance(SketchAxes({6.,8.},30.,true).local({24.,0.}),
                   {-11.58845726812,-15.92820323028}) < 1e-9);
    CHECK(distance(SketchAxes({6.,8.},0.,false).local({24.,0.}),{18.,-8.}) < 1e-9);
    CHECK(distance(SketchAxes({},0.,false).local({26.,18.}),{26.,18.}) == 0.);
    constexpr double tau = 2 * std::numbers::pi;
    auto ellipse = [](Point c, double rx, double ry) {
        return [=](double t, Point& p) {
            p = {c.x + rx * std::cos(t), c.y + ry * std::sin(t)};
            return true;
        };
    };
    for (Point c : { Point{26, 18}, Point{-1e6, 1e6} }) {
        for (double r : {1e-4, 4., 20000.}) {
            const auto result = fullCircle(true, true, 0.3, tau + 0.3, ellipse(c, r, r));
            CHECK(result && distance(result->center, c) < 1e-8);
            CHECK(std::abs(result->radius - r) < 1e-8);
        }
    }
    auto circle = ellipse({}, 1, 1);
    CHECK(!fullCircle(true, false, 0., tau, circle));
    CHECK(!fullCircle(false, true, 0., tau, circle));
    CHECK(!fullCircle(true, true, 0., tau - 0.01, circle));
    CHECK(!fullCircle(true, true, 0., tau * 3., circle));
    CHECK(fullCircle(true, true, -tau, 0., ellipse({0.,0.},1.,-1.)));
    CHECK(!fullCircle(true, true, 0., tau, [circle](double t,Point& p){
        return circle(t<=std::numbers::pi ? t : -t,p);
    }));
    CHECK(!fullCircle(true, true, 0., INFINITY, circle));
    CHECK(!fullCircle(true, true, 0., tau, ellipse({}, 4, 4.000001)));
    CHECK(!fullCircle(true, true, 0., tau, ellipse({}, 1, 0)));
    CHECK(!fullCircle(true, true, 0., tau, ellipse({}, 0, 0)));
    CHECK(!fullCircle(true, true, 0., tau, [](double, Point&) { return false; }));
    CHECK(!fullCircle(true, true, 0., tau, ellipse({NAN,0}, 1, 1)));
    std::cout << "ProjectionModeTests passed\n";
    return 0;
} catch (const std::exception& ex) {
    std::cerr << ex.what() << '\n';
    return 1;
}
