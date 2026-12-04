"""Versioned completed-game archives; privileged analysis data, not agent input."""

from dataclasses import asdict
import json
from pathlib import Path

from .engine import Bid, Challenge, Game, RULES_VERSION

RECORD_VERSION = "perudo-record-1"


def event_data(event):
    # JSON-normalize tuples so on-disk and in-memory comparisons agree.
    return {"type": type(event).__name__, **json.loads(json.dumps(asdict(event)))}


def action_data(action):
    return {"type": type(action).__name__, **asdict(action)}


def agent_data(agent):
    names = ("beta", "bluff", "min_probability", "bluff_rate", "min_truth",
             "max_truth", "protect_challenge")
    return {"class": type(agent).__name__,
            "parameters": {key: getattr(agent, key) for key in names if hasattr(agent, key)}}


def write_record(path, record):
    """Never overwrite a previously recorded game."""
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2)
        stream.write("\n")


def replay_record(path) -> dict:
    """Replay using archived reveals, independent of RNG algorithms and agents.

    Check every recorded event and the final result. Reject unsupported formats,
    unfinished games and altered/inconsistent moves or reveals.
    """
    record = json.loads(Path(path).read_text(encoding="utf-8"))
    if record.get("record_version") != RECORD_VERSION or record.get("rules_version") != RULES_VERSION:
        raise ValueError("Unsupported record or rules version")
    rolls = {}
    for move in record["moves"]:
        event = move["event"]
        if event["type"] == "RoundResult":
            number = event["round_number"]
            if number in rolls:
                raise ValueError("Duplicate round reveal")
            rolls[number] = event["revealed_dice"]
    def roller(counts, number):
        if number not in rolls:
            raise ValueError("Missing round reveal: record must contain a completed game")
        return rolls[number]
    game = Game(record["players"], starter=record["starter"], roller=roller)
    rounds = 0
    for move in record["moves"]:
        data = move["action"]
        if data["type"] == "Bid":
            action = Bid(data["quantity"], data["face"])
        elif data == {"type": "Challenge"}:
            action = Challenge()
        else:
            raise ValueError("Unknown recorded action")
        event = game.step(move["player"], action)
        if event_data(event) != move["event"]:
            raise ValueError("Recorded event disagrees with replay")
        rounds += move["event"]["type"] == "RoundResult"
    result = {"winner": game.winner, "actions": len(record["moves"]), "rounds": rounds,
              "final_counts": list(game.observe(0).dice_counts)}
    if not game.terminal or result != record["result"]:
        raise ValueError("Recorded final result disagrees with replay")
    return result


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    print(json.dumps(replay_record(parser.parse_args().record), indent=2))
