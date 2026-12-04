"""Reproducible smoke/performance harness, not a competitive baseline agent."""

import argparse
import json
import platform
from pathlib import Path
from random import Random
from time import perf_counter

from perudo import Game, RULES_VERSION


def benchmark(games=1000, seed=20261119):
    results = []
    for players in range(2, 6):
        traces = []
        rng = Random(seed + players)
        start = perf_counter()
        for index in range(games):
            game = Game(players, seed=seed + index)
            trace = []
            while not game.terminal:
                player = game.current_player
                action = rng.choice(game.legal_actions())
                game.step(player, action)
                trace.append((player, action))
            traces.append((trace, game.winner))
        simulation_seconds = perf_counter() - start
        transitions = sum(len(trace) for trace, _ in traces)
        # Replay timing excludes move selection, observation creation and trace
        # construction, but includes game initialization and the Python loop.
        start = perf_counter()
        for index, (trace, expected_winner) in enumerate(traces):
            game = Game(players, seed=seed + index)
            for player, action in trace:
                game.step(player, action)
            assert game.winner == expected_winner
        replay_seconds = perf_counter() - start
        results.append({
            "players": players, "games": games, "transitions": transitions,
            "simulation_seconds": simulation_seconds,
            "games_per_second": games / simulation_seconds,
            "replay_seconds": replay_seconds,
            "engine_transitions_per_second": transitions / replay_seconds,
        })
    return {
        "rules_version": RULES_VERSION, "seed": seed,
        "python": platform.python_version(), "platform": platform.platform(),
        "processor": platform.processor(),
        "policy": "uniform random legal action; separate seeded policy RNG",
        "logging": "in-memory action traces; no per-move disk or console output",
        "timing": "single process; simulation includes trace recording; replay includes initialization",
        "results": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=1000, help="Games per player count")
    parser.add_argument("--seed", type=int, default=20261119)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.games < 1:
        parser.error("--games must be positive")
    report = json.dumps(benchmark(args.games, args.seed), indent=2)
    if args.output:
        args.output.write_text(report + "\n", encoding="utf-8")
    print(report)
