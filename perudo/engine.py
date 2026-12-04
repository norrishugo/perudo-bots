"""Five-dice Perudo, for two to five players in ascending cyclic seat order.

Game is the trusted mutable authority. Frozen observations and events are the
only objects intended for players. There are no agent, UI or ML dependencies.
"""

from dataclasses import dataclass
from functools import lru_cache
from random import Random
from typing import Callable

RULES_VERSION = "perudo-1.0"


class IllegalAction(ValueError):
    """A rejected action; rejection does not change the game."""


@dataclass(frozen=True, slots=True)
class Bid:
    quantity: int
    face: int

    def __post_init__(self):
        if type(self.quantity) is not int or self.quantity < 1:
            raise ValueError("Bid quantity must be a positive integer")
        if type(self.face) is not int or not 1 <= self.face <= 6:
            raise ValueError("Bid face must be an integer from 1 to 6")


@dataclass(frozen=True, slots=True)
class Challenge:
    pass


Action = Bid | Challenge


def _is_raise(previous: Bid | None, bid: Bid) -> bool:
    if previous is None:
        return True
    if previous.face == 1:
        return (bid.quantity > previous.quantity if bid.face == 1
                else bid.quantity >= 2 * previous.quantity + 1)
    if bid.face == 1:
        return bid.quantity >= (previous.quantity + 1) // 2
    return (bid.quantity > previous.quantity or
            (bid.quantity == previous.quantity and bid.face > previous.face))


@lru_cache(maxsize=4096, typed=True)
def legal_actions(total_dice: int, previous: Bid | None = None) -> tuple[Action, ...]:
    """Public bidding menu; order is quantity then face, with challenge last.

    Independent of hidden dice. Game.legal_actions additionally checks whose
    turn it is and whether the game has ended. Cached tuples are immutable.
    """
    if type(total_dice) is not int or not 1 <= total_dice <= 25:
        raise ValueError("Total dice must be an integer from 1 to 25")
    if previous is not None and (type(previous) is not Bid or previous.quantity > total_dice):
        raise ValueError("Previous bid must fit the total dice")
    bids = tuple(Bid(q, f) for q in range(1, total_dice + 1)
                 for f in range(1, 7) if _is_raise(previous, Bid(q, f)))
    return bids + ((Challenge(),) if previous is not None else ())


@dataclass(frozen=True, slots=True)
class BidEvent:
    round_number: int
    player: int
    bid: Bid


@dataclass(frozen=True, slots=True)
class RoundResult:
    round_number: int
    bidder: int
    challenger: int
    bid: Bid
    revealed_dice: tuple[tuple[int, ...], ...]
    matching_dice: int
    bid_true: bool
    loser: int
    eliminated: bool
    next_starter: int | None
    winner: int | None


@dataclass(frozen=True, slots=True)
class Observation:
    rules_version: str
    player: int
    own_dice: tuple[int, ...]
    dice_counts: tuple[int, ...]
    active_players: tuple[int, ...]
    current_player: int | None
    round_number: int
    current_bid: Bid | None
    current_bidder: int | None
    history: tuple[BidEvent, ...]
    winner: int | None

    @property
    def terminal(self) -> bool:
        return self.winner is not None

    @property
    def legal_actions(self) -> tuple[Action, ...]:
        if self.terminal or self.player != self.current_player:
            return ()
        return legal_actions(sum(self.dice_counts), self.current_bid)


# Trusted test/replay hook: one hand per seat, including empty eliminated hands.
Roller = Callable[[tuple[int, ...], int], tuple[tuple[int, ...], ...]]


class Game:
    """Authoritative state; no automatic agent calls and no retained old rounds.

    Seeds reproduce the starter and rolls for the same action sequence. Agent
    randomness belongs to the runner. An explicit starter supports balanced
    evaluations. A custom roller is a trusted testing/replay facility only.
    """

    def __init__(self, players: int = 2, *, seed: int | None = None,
                 starter: int | None = None, roller: Roller | None = None):
        if type(players) is not int or not 2 <= players <= 5:
            raise ValueError("Player count must be an integer from 2 to 5")
        if starter is not None and (type(starter) is not int or not 0 <= starter < players):
            raise ValueError("Starter must be a valid seat")
        self._rng = Random(seed)
        self._roller = roller
        self._counts = (5,) * players
        self._current_player = self._rng.randrange(players) if starter is None else starter
        self._round = 1
        self._bid: Bid | None = None
        self._bidder: int | None = None
        self._history: list[BidEvent] = []
        self._winner: int | None = None
        self._hands = self._roll(self._counts, self._round)

    def _roll(self, counts: tuple[int, ...], round_number: int) -> tuple[tuple[int, ...], ...]:
        if self._roller is None:
            return tuple(tuple(self._rng.randint(1, 6) for _ in range(n)) for n in counts)
        hands = tuple(tuple(hand) for hand in self._roller(counts, round_number))
        if len(hands) != len(counts) or any(len(h) != n for h, n in zip(hands, counts)):
            raise ValueError("Roller must return exactly the remaining dice for each seat")
        if any(type(d) is not int or not 1 <= d <= 6 for h in hands for d in h):
            raise ValueError("Roller returned an invalid die")
        return hands

    @property
    def current_player(self) -> int | None:
        return self._current_player

    @property
    def winner(self) -> int | None:
        return self._winner

    @property
    def terminal(self) -> bool:
        return self._winner is not None

    def _check_player(self, player: int):
        if type(player) is not int or not 0 <= player < len(self._counts):
            raise ValueError("Player must be a valid seat")

    def observe(self, player: int) -> Observation:
        """Detached immutable view, also available to eliminated seats."""
        self._check_player(player)
        return Observation(
            RULES_VERSION, player, self._hands[player], self._counts,
            tuple(i for i, n in enumerate(self._counts) if n),
            self._current_player, self._round, self._bid, self._bidder,
            tuple(self._history), self._winner,
        )

    def legal_actions(self, player: int | None = None) -> tuple[Action, ...]:
        """Return the acting seat's menu, or empty for an inactive seat."""
        if player is not None:
            self._check_player(player)
        if self.terminal or (player is not None and player != self._current_player):
            return ()
        return legal_actions(sum(self._counts), self._bid)

    @staticmethod
    def _next_player(player: int, counts: tuple[int, ...]) -> int:
        for offset in range(1, len(counts) + 1):
            candidate = (player + offset) % len(counts)
            if counts[candidate]:
                return candidate
        raise RuntimeError("No active players")

    def step(self, player: int, action: Action) -> BidEvent | RoundResult:
        """Validate then apply one action. Broadcast the returned public event.

        A challenge returns the OLD hands as a public reveal, while the engine
        immediately prepares the next round with fresh private hands. Runners
        must deliver that event to all agents before their next decision if
        agents are to learn from reveals. Old history is not saved by Game.
        """
        self._check_player(player)
        if self.terminal:
            raise IllegalAction("The game has ended")
        if player != self._current_player:
            raise IllegalAction("It is not this player's turn")
        if type(action) is Bid:
            if action.quantity > sum(self._counts) or not _is_raise(self._bid, action):
                raise IllegalAction("Bid must be a legal raise within the total dice")
            event = BidEvent(self._round, player, action)
            self._bid, self._bidder = action, player
            self._history.append(event)
            self._current_player = self._next_player(player, self._counts)
            return event
        if type(action) is not Challenge:
            raise IllegalAction("Expected Bid or Challenge")
        if self._bid is None:
            raise IllegalAction("There is no bid to challenge")

        bid = self._bid
        matches = sum(d == bid.face or (bid.face != 1 and d == 1)
                      for hand in self._hands for d in hand)
        bid_true = matches >= bid.quantity
        loser = player if bid_true else self._bidder
        assert loser is not None and self._bidder is not None
        counts_list = list(self._counts)
        counts_list[loser] -= 1
        counts = tuple(counts_list)
        active = tuple(i for i, n in enumerate(counts) if n)
        winner = active[0] if len(active) == 1 else None
        starter = None if winner is not None else (
            loser if counts[loser] else self._next_player(loser, counts))
        event = RoundResult(self._round, self._bidder, player, bid, self._hands,
                            matches, bid_true, loser, counts[loser] == 0, starter, winner)
        # Prepare before committing so malformed scripted rolls cannot partially
        # resolve a challenge. Terminal games do not consume another roll.
        hands = (tuple(hand if counts[i] else () for i, hand in enumerate(self._hands))
                 if winner is not None else self._roll(counts, self._round + 1))
        self._counts, self._hands = counts, hands
        self._winner, self._current_player = winner, starter
        self._bid, self._bidder = None, None
        self._history.clear()
        if winner is None:
            self._round += 1
        return event
