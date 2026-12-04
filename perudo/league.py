"""Frozen, stratified evaluation against historical policies. No training loop."""

import argparse
import json
from math import isfinite, log, sqrt
from pathlib import Path
import platform
from random import Random
from statistics import mean
from time import perf_counter

from .checkpoints import ROOT, canonical_hash, digest, load_policy
from .engine import RoundResult, RULES_VERSION
from .runner import play_game, _wilson


def read_suite(path: Path) -> dict:
    suite = json.loads(Path(path).read_text(encoding="utf-8"))
    lock = Path(str(path) + ".sha256").read_text().strip()
    if canonical_hash(suite) != lock:
        raise ValueError("Suite changed: create a newly versioned suite and lock")
    validate_suite(suite)
    return suite


def validate_suite(suite):
    if suite["format"] != "perudo-suite-1" or suite["rules_version"] != RULES_VERSION:
        raise ValueError("Unsupported suite/rules")
    if suite["split"] not in ("training", "tuning", "evaluation"):
        raise ValueError("Unknown split")
    if type(suite["cycles"]) is not int or suite["cycles"] < 1:
        raise ValueError("cycles must be positive")
    ids = [t["id"] for t in suite["tables"]]
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("Table IDs must be nonempty and unique")
    if any(not 1 <= len(t["opponents"]) <= 4 for t in suite["tables"]):
        raise ValueError("Tables must have 2–5 players including the candidate")
    for table in suite["tables"]:
        if any(op not in suite["opponents"] for op in table["opponents"]):
            raise ValueError("Unknown opponent")
    settings = suite["promotion"]
    if not isfinite(settings["alpha"]) or not 0 < settings["alpha"] < 1:
        raise ValueError("alpha must be in (0, 1)")
    if any(not isfinite(settings[k]) or not 0 <= settings[k] <= 1 for k in ("min_macro_gain", "max_table_loss")):
        raise ValueError("Promotion margins must be in [0, 1]")


def schedule(suite: dict, candidate_id: str):
    """Every candidate-seat × starting-seat pair per cycle, fresh RNG streams.

    Non-candidate seats are shuffled each game; repeats are separate instances.
    Candidate IDs deliberately give independent streams (not falsely paired
    games after policies diverge). Stream namespaces also separate splits.
    """
    validate_suite(suite)
    for table in suite["tables"]:
        n = 1 + len(table["opponents"])
        for cycle in range(suite["cycles"]):
            for seat in range(n):
                for starter in range(n):
                    key = [suite["id"], suite["split"], suite["seed"], candidate_id,
                           table["id"], cycle, seat, starter]
                    rng = Random(int(canonical_hash(key), 16))
                    opponents = list(table["opponents"])
                    rng.shuffle(opponents)
                    lineup = opponents[:seat] + [None] + opponents[seat:]
                    yield {"table": table["id"], "cycle": cycle, "candidate_seat": seat,
                           "starter": starter, "lineup": lineup,
                           "game_seed": rng.getrandbits(128),
                           "agent_seeds": [rng.getrandbits(128) for _ in range(n)]}


class MeasuredAgent:
    def __init__(self, agent, seat):
        self.agent, self.seat = agent, seat

    def reset(self, seed):
        self.agent.reset(seed)
        self.active_rounds = self.losses = self.challenges = self.correct_challenges = 0
        self.decisions = 0
        self.decision_seconds = 0.0
        self.active = True

    def choose_action(self, observation):
        start = perf_counter()
        action = self.agent.choose_action(observation)
        self.decision_seconds += perf_counter() - start
        self.decisions += 1
        return action

    def on_event(self, event):
        if isinstance(event, RoundResult):
            self.active_rounds += self.active
            if event.loser == self.seat:
                self.losses += 1
                if event.eliminated:
                    self.active = False
            if event.challenger == self.seat:
                self.challenges += 1
                self.correct_challenges += not event.bid_true
        self.agent.on_event(event)


def summarize(rows):
    wins = sum(r["won"] for r in rows)
    active = sum(r["active_rounds"] for r in rows)
    challenges = sum(r["challenges"] for r in rows)
    decisions = sum(r["decisions"] for r in rows)
    return {"games": len(rows), "wins": wins, "win_rate": wins / len(rows),
            "wilson_95_interval": _wilson(wins, len(rows)),
            "mean_game_rounds": mean(r["rounds"] for r in rows),
            "mean_final_dice": mean(r["final_dice"] for r in rows),
            "dice_lost_per_active_round": sum(r["losses"] for r in rows) / active if active else None,
            "challenge_accuracy": sum(r["correct_challenges"] for r in rows) / challenges if challenges else None,
            "challenges": challenges,
            "mean_decision_ms": 1000 * sum(r["decision_seconds"] for r in rows) / decisions if decisions else None}


def report_for(suite, rows):
    tables = {}
    for table in suite["tables"]:
        games = [r for r in rows if r["table"] == table["id"]]
        n = len(table["opponents"]) + 1
        tables[table["id"]] = {
            "players": n, "opponents": table["opponents"], **summarize(games),
            "by_seat": {str(s): summarize([r for r in games if r["candidate_seat"] == s]) for s in range(n)},
            "by_start_offset": {str(s): summarize([r for r in games if (r["starter"]-r["candidate_seat"]) % n == s]) for s in range(n)}}
    sizes = sorted({t["players"] for t in tables.values()})
    by_size = {str(n): mean(t["win_rate"] for t in tables.values() if t["players"] == n) for n in sizes}
    weights = {tid: 1 / len(sizes) / sum(t["players"] == table["players"] for t in tables.values())
               for tid, table in tables.items()}
    return {"tables": tables, "by_player_count_equal_table_win_rate": by_size,
            "macro_win_rate": sum(weights[k] * t["win_rate"] for k, t in tables.items()),
            "table_weights": weights,
            "weighting": "equal player-count weight, then equal table weight within each count"}


def run(suite_path, candidate_path, output_dir, checkpoint_root=ROOT / "league" / "checkpoints"):
    suite = read_suite(Path(suite_path))
    candidate = json.loads(Path(candidate_path).read_text(encoding="utf-8"))
    if not isinstance(candidate.get("id"), str) or not candidate["id"]:
        raise ValueError("Candidate needs a stable, nonempty ID")
    factory, manifest = load_policy(candidate["policy"], checkpoint_root)
    opponents, opponent_manifests = {}, {}
    for key, spec in suite["opponents"].items():
        opponents[key], opponent_manifests[key] = load_policy(spec, checkpoint_root)
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=False)
    metadata = {"format": "perudo-league-report-1", "suite": suite,
                "suite_sha256": canonical_hash(suite), "candidate": candidate,
                "candidate_manifest": manifest, "opponent_manifests": opponent_manifests,
                "python": platform.python_version(), "platform": platform.platform(),
                "evaluation_code_sha256": {name: digest((ROOT / "perudo" / name).read_bytes())
                    for name in ("league.py", "runner.py", "checkpoints.py", "engine.py")}}
    (output / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    rows = []
    with (output / "games.jsonl").open("x", encoding="utf-8") as stream:
        for job in schedule(suite, candidate["id"]):
            seat = job["candidate_seat"]
            measured = MeasuredAgent(factory(), seat)
            agents = [measured if label is None else opponents[label]() for label in job["lineup"]]
            result = play_game(agents, game_seed=job["game_seed"],
                               agent_seeds=tuple(job["agent_seeds"]), starter=job["starter"])
            row = {**job, "won": result.winner == seat, "winner": result.winner,
                   "actions": result.actions, "rounds": result.rounds,
                   "final_dice": result.final_counts[seat],
                   **{key: getattr(measured, key) for key in ("active_rounds", "losses", "challenges",
                          "correct_challenges", "decisions", "decision_seconds")}}
            stream.write(json.dumps(row) + "\n")
            stream.flush()
            rows.append(row)
    report = {**metadata, **report_for(suite, rows), "games": len(rows), "complete": True}
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (output / "report.md").write_text(markdown(report), encoding="utf-8")
    return report


def markdown(report):
    lines = [f"# Evaluation: {report['candidate']['id']}", "",
             f"Split: {report['suite']['split']}; suite: {report['suite']['id']}; games: {report['games']}.", "",
             f"Macro win rate: {report['macro_win_rate']:.1%}. Equal weight per player count, then per table.", "",
             "| Table | Players | Games | Wins | Win rate | Approx. 95% interval |",
             "|---|---:|---:|---:|---:|---| "]
    for name, t in report["tables"].items():
        lo, hi = t["wilson_95_interval"]
        lines.append(f"| {name} | {t['players']} | {t['games']} | {t['wins']} | {t['win_rate']:.1%} | {lo:.1%}–{hi:.1%} |")
    lines += ["", "Head-to-head rows form a candidate-versus-opponent matchup matrix; mixed tables are reported separately.",
              "Seat/start-position breakdowns, diagnostics, seeds and versions are in report.json and games.jsonl.",
              "Wilson intervals are descriptive, pointwise approximations. Promotion uses conservative simultaneous bounds.",
              "Do not tune on evaluation outcomes; a new evaluation suite is needed after repeated selection on these seeds.", ""]
    return "\n".join(lines)


def regression(baseline, candidate):
    """Independent-stream Hoeffding bounds; no unjustified paired-roll claim."""
    for report in (baseline, candidate):
        if not report.get("complete") or report["suite"]["split"] != "evaluation":
            raise ValueError("Promotion requires completed evaluation reports")
    for field in ("suite_sha256", "opponent_manifests", "evaluation_code_sha256"):
        if baseline[field] != candidate[field]:
            raise ValueError(f"Reports are not comparable: {field}")
    if baseline["candidate"]["id"] == candidate["candidate"]["id"]:
        raise ValueError("Use distinct candidate IDs to get independent game streams")
    settings = candidate["suite"]["promotion"]
    alpha = settings["alpha"]
    m = len(candidate["tables"]) + 1
    factor = log(2 * m / alpha) / 2
    differences = {}
    variance_bound = 0
    for key, current in candidate["tables"].items():
        old = baseline["tables"][key]
        v = 1/current["games"] + 1/old["games"]
        radius = sqrt(factor*v)
        delta = current["win_rate"] - old["win_rate"]
        differences[key] = {"change": delta, "simultaneous_interval": [max(-1, delta-radius), min(1, delta+radius)]}
        variance_bound += candidate["table_weights"][key]**2 * v
    delta = candidate["macro_win_rate"] - baseline["macro_win_rate"]
    radius = sqrt(factor*variance_bound)
    macro_interval = [max(-1, delta-radius), min(1, delta+radius)]
    bad = [k for k, v in differences.items() if v["simultaneous_interval"][1] < -settings["max_table_loss"]]
    safe = all(v["simultaneous_interval"][0] >= -settings["max_table_loss"] for v in differences.values())
    status = "regression" if bad else "promote" if safe and macro_interval[0] > settings["min_macro_gain"] else "inconclusive"
    return {"baseline": baseline["candidate"]["id"], "candidate": candidate["candidate"]["id"],
            "status": status, "macro_change": delta, "macro_simultaneous_interval": macro_interval,
            "tables": differences, "confirmed_regressions": bad, "criteria": settings,
            "method": "Independent-game Hoeffding bounds; union bound across tables and macro. No automatic promotion mutation."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    evaluate = sub.add_parser("run")
    evaluate.add_argument("--suite", type=Path, required=True)
    evaluate.add_argument("--candidate", type=Path, required=True)
    evaluate.add_argument("--output", type=Path, required=True)
    compare = sub.add_parser("compare")
    compare.add_argument("baseline", type=Path)
    compare.add_argument("candidate", type=Path)
    compare.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "run":
        result = run(args.suite, args.candidate, args.output)
        print(f"Completed {result['games']} games; report: {args.output / 'report.md'}")
    else:
        result = regression(json.loads(args.baseline.read_text()), json.loads(args.candidate.read_text()))
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, indent=2)
            stream.write("\n")
        print(json.dumps(result, indent=2))
