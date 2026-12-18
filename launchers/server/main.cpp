// Headless game server skeleton over the installed Luminumbra SDK.
//
// It composes game modules on the engine's module registry, runs a fixed-step
// clock through a compiled phase schedule and exposes a headless command. It
// reads no files and owns no game rules yet: mechanics, configuration and
// content arrive with the extraction issues. See docs/standalone-launchers.md.

#include <luminumbra/core/CommandRegistry.h>
#include <luminumbra/core/SimulationClock.h>
#include <luminumbra/modules/ModuleRegistry.h>
#include <luminumbra/modules/PhaseScheduler.h>

#include <charconv>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <string>
#include <string_view>

namespace {

constexpr std::uint32_t kMaxTicks = 100000;

struct Session {
    bool clock_ready = false;
    bool running = false;
    std::uint64_t ticks = 0;
    std::uint64_t checksum = 0;
};

bool ParseTicks(int argc, char** argv, std::uint32_t& ticks) {
    for (int i = 1; i < argc; ++i) {
        if (std::strcmp(argv[i], "--ticks") != 0 || i + 1 >= argc) {
            return false;
        }
        const std::string_view text(argv[++i]);
        const auto [end, error] = std::from_chars(text.data(), text.data() + text.size(), ticks);
        if (error != std::errc{} || end != text.data() + text.size() || ticks == 0 ||
            ticks > kMaxTicks) {
            return false;
        }
    }
    return true;
}

} // namespace

int main(int argc, char** argv) {
    using namespace Luminumbra;
    std::uint32_t requested = 4;
    if (!ParseTicks(argc, argv, requested)) {
        std::cerr << "usage: luminumbra_game_server [--ticks 1.." << kMaxTicks << "]\n";
        return 2;
    }

    Session session;
    ModuleRegistry modules;
    const ModuleDescriptor game{"game.session",
                                {"game.session"},
                                {"engine.clock"},
                                [](void* context) noexcept {
                                    auto& state = *static_cast<Session*>(context);
                                    state.running = state.clock_ready;
                                    return state.running;
                                },
                                [](void* context) noexcept {
                                    static_cast<Session*>(context)->running = false;
                                },
                                &session};
    const ModuleDescriptor clock{"engine.clock",
                                 {"engine.clock"},
                                 {},
                                 [](void* context) noexcept {
                                     static_cast<Session*>(context)->clock_ready = true;
                                     return true;
                                 },
                                 [](void* context) noexcept {
                                     static_cast<Session*>(context)->clock_ready = false;
                                 },
                                 &session};
    if (modules.register_module(game) != ModuleResult::Ok ||
        modules.register_module(clock) != ModuleResult::Ok ||
        modules.startup() != ModuleResult::Ok || !session.running) {
        std::cerr << "module startup failed\n";
        return 3;
    }

    Commands::Registry commands;
    Commands::Definition status;
    status.name = "game.status";
    status.description = "Report the session tick count";
    status.state = &session;
    status.execute = [](void* context, const Commands::Invocation&) {
        const auto& state = *static_cast<const Session*>(context);
        return Commands::Result{Commands::Status::Ok,
                                state.running ? "ok" : "stopped"};
    };
    if (!commands.Register(status)) {
        return 4;
    }
    commands.Seal();

    PhaseScheduler scheduler;
    if (scheduler.compile({"simulate", "publish"},
                          {{"game.rules", "simulate", {}},
                           {"game.snapshot", "publish", {}}}) != ScheduleResult::Ok) {
        return 5;
    }

    luminumbra::core::SimulationClock time;
    while (session.ticks < requested) {
        const auto steps = time.advance(time.fixed_dt());
        for (std::uint32_t step = 0; step < steps && session.ticks < requested; ++step) {
            const auto visit = [&](std::string_view task) {
                if (task == "game.rules") {
                    ++session.ticks;
                } else if (task == "game.snapshot") {
                    session.checksum = session.checksum * 1099511628211ULL + session.ticks;
                }
            };
            if (scheduler.execute(0, visit) != ScheduleResult::Ok ||
                scheduler.execute(1, visit) != ScheduleResult::Ok) {
                return 6;
            }
        }
    }

    const auto reply = commands.Submit("game.status");
    if (reply.status != Commands::Status::Ok) {
        return 7;
    }
    std::cout << "luminumbra_game_server sdk=" << LUMINUMBRA_GAME_SDK_VERSION
              << " engine=" << std::string_view(LUMINUMBRA_GAME_ENGINE_COMMIT).substr(0, 12)
              << " ticks=" << session.ticks << " status=" << reply.message
              << " checksum=" << session.checksum
              << " lifecycle=" << modules.execution_trace_hash() << "\n";
    return modules.shutdown() == ModuleResult::Ok && !session.running ? 0 : 8;
}
