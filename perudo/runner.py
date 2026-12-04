"""Small local comparison runner; no training or persistent league."""

import argparse
from dataclasses import dataclass, asdict
import json
from math import sqrt
from pathlib import Path
from random import Random
from time import perf_counter

from .agents import (Agent, BayesianAgent, ProbabilityAgent, RandomAgent,
                     ConservativeAgent, AggressiveAgent, BluffAgent)
from .engine import Game, RoundResult, RULES_VERSION
from .records import RECORD_VERSION, action_data, agent_data, event_data, write_record


@dataclass(frozen=True)
class GameResult:
    winner: int
    actions: int
    rounds: int
    final_counts: tuple[int, ...]


def play_game(agents: list[Agent], *, game_seed: int, agent_seeds: tuple[int, ...],
              starter: int | None = None, record_path: Path | None = None) -> GameResult:
    if len(agent_seeds) != len(agents) or len({id(a) for a in agents}) != len(agents):
        raise ValueError("Provide a separate agent instance and seed for each seat")
    game = Game(len(agents), seed=game_seed, starter=starter)
    record = None
    if record_path is not None:
        if Path(record_path).exists():
            raise FileExistsError(record_path)
        record = {"record_version": RECORD_VERSION, "rules_version": RULES_VERSION,
                  "players": len(agents), "starter": game.current_player,
                  "game_seed": game_seed, "agent_seeds": list(agent_seeds),
                  "agents": [agent_data(a) for a in agents], "moves": []}
    for agent, seed in zip(agents, agent_seeds):
        agent.reset(seed)
    actions = rounds = 0
    while not game.terminal:
        seat = game.current_player
        action = agents[seat].choose_action(game.observe(seat))
        event = game.step(seat, action)  # Invalid actions/errors fail visibly.
        if record is not None:
            record["moves"].append({"player": seat, "action": action_data(action), "event": event_data(event)})
        for agent in agents:
            agent.on_event(event)
        actions += 1
        rounds += isinstance(event, RoundResult)
    result = GameResult(game.winner, actions, rounds, game.observe(0).dice_counts)
    if record is not None:
        record["result"] = asdict(result)
        write_record(record_path, record)
    return result


def _wilson(wins, games):
    z = 1.959963984540054
    p = wins / games
    denominator = 1 + z*z / games
    center = (p + z*z / (2*games)) / denominator
    half = z * sqrt(p*(1-p)/games + z*z/(4*games*games)) / denominator
    return [max(0.0, center-half), min(1.0, center+half)]


FACTORIES = {"random": RandomAgent, "probability": ProbabilityAgent, "bayesian": BayesianAgent,
             "conservative": ConservativeAgent, "aggressive": AggressiveAgent, "bluff": BluffAgent}


def compare(names: list[str], *, games: int = 90, seed: int = 20261119,
            records_dir: Path | None = None) -> dict:
    if not 2 <= len(names) <= 5 or any(n not in FACTORIES for n in names):
        raise ValueError("Choose 2–5 entries from " + ", ".join(FACTORIES))
    if games < 1 or games % len(names):
        raise ValueError("Game count must be a positive multiple of the table size for balanced seating")
    wins = [0] * len(names)
    actions = rounds = 0
    seeds = Random(seed)
    if records_dir is not None:
        records_dir = Path(records_dir)
        records_dir.mkdir(parents=True, exist_ok=True)
        if any((records_dir / f"game_{i:05d}.json").exists() for i in range(games)):
            raise FileExistsError("Record files already exist; choose a new directory")
    start = perf_counter()
    for index in range(games):
        # Rotate entries through every seat and opener; use fresh game seeds.
        order = [(seat + index) % len(names) for seat in range(len(names))]
        agents = [FACTORIES[names[entry]]() for entry in order]
        result = play_game(agents, game_seed=seeds.getrandbits(64),
                           agent_seeds=tuple(seeds.getrandbits(64) for _ in names), starter=0,
                           record_path=records_dir / f"game_{index:05d}.json" if records_dir is not None else None)
        wins[order[result.winner]] += 1
        actions += result.actions
        rounds += result.rounds
    return {
        "rules_version": RULES_VERSION, "seed": seed, "games": games,
        "agent_configurations": [agent_data(FACTORIES[name]()) for name in names],
        "records_directory": str(records_dir) if records_dir is not None else None,
        "seating": "cyclic balanced rotation, seat 0 opens; fresh game and policy seeds",
        "policy": "probability and bayesian maximize immediate safety; random tie breaking",
        "bayesian_model": {"beta": 8.0, "uniform_action_mixture": 0.15},
        "seconds": perf_counter() - start, "actions": actions, "rounds": rounds,
        "results": [{"entry": i, "agent": name, "wins": wins[i],
                     "win_rate": wins[i]/games, "wilson_95_interval": _wilson(wins[i], games)}
                    for i, name in enumerate(names)],
        "limitations": "Exploratory fixed-table comparison, not a strength ranking; intervals are approximate binomial summaries.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agents", nargs="+", choices=FACTORIES, default=["random", "probability", "bayesian"])
    parser.add_argument("--games", type=int, default=90)
    parser.add_argument("--seed", type=int, default=20261119)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--records-dir", type=Path, help="Save completed move-by-move game archives")
    args = parser.parse_args()
    if not 2 <= len(args.agents) <= 5 or args.games < 1 or args.games % len(args.agents):
        parser.error("Use 2–5 agents and a positive game count divisible by the number of agents")
    report = json.dumps(compare(args.agents, games=args.games, seed=args.seed,
                                records_dir=args.records_dir), indent=2)
    if args.output:
        args.output.write_text(report + "\n", encoding="utf-8")
    print(report)
