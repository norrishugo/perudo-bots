"""Non-learning agents using only observations and public events.

The Bayesian agent is exact for its deliberately simple assumed bidding model,
not a claim that real opponents follow that model or that its policy is optimal.
"""

from functools import lru_cache
from math import comb, exp, factorial, isfinite, log
from random import Random
from typing import Protocol

from .engine import Action, Bid, BidEvent, Challenge, Observation, RoundResult, legal_actions


class Agent(Protocol):
    def reset(self, seed: int) -> None: ...
    def choose_action(self, observation: Observation) -> Action: ...
    def on_event(self, event: BidEvent | RoundResult) -> None: ...


@lru_cache(maxsize=256)
def binomial_pmf(n: int, face: int) -> tuple[float, ...]:
    p = 1 / 6 if face == 1 else 1 / 3
    return tuple(comb(n, k) * p**k * (1 - p)**(n-k) for k in range(n+1))


@lru_cache(maxsize=4096)
def binomial_tail(n: int, needed: int, face: int) -> float:
    if needed <= 0:
        return 1.0
    if needed > n:
        return 0.0
    return min(1.0, sum(binomial_pmf(n, face)[needed:]))


def matches(hand: tuple[int, ...], face: int) -> int:
    return sum(d == face or (face != 1 and d == 1) for d in hand)


def naive_probability(observation: Observation, bid: Bid) -> float:
    """P(bid true | own hand), ignoring information contained in public bids."""
    unseen = sum(observation.dice_counts) - len(observation.own_dice)
    return binomial_tail(unseen, bid.quantity - matches(observation.own_dice, bid.face), bid.face)


class RandomAgent:
    """Uniform across all legal actions, including challenge when available."""

    def __init__(self, seed: int | None = None):
        self._rng = Random(seed)

    def reset(self, seed: int) -> None:
        self._rng.seed(seed)

    def on_event(self, event: BidEvent | RoundResult) -> None:
        # Current agents use observations only; hook allows future memory.
        pass

    def choose_action(self, observation: Observation) -> Action:
        actions = observation.legal_actions
        if not actions:
            raise ValueError("Agent needs a live observation for its own turn")
        return self._rng.choice(actions)


class ProbabilityAgent(RandomAgent):
    """Greedy immediate-safety heuristic, with seeded random tie-breaking.

    A bid scores P(it is true); a challenge scores P(current bid is false).
    These are comparable one-step proxies, not full-game action values.
    """

    def probabilities(self, observation: Observation) -> dict[Bid, float]:
        bids = [a for a in observation.legal_actions if isinstance(a, Bid)]
        if observation.current_bid is not None:
            bids.append(observation.current_bid)
        return {bid: naive_probability(observation, bid) for bid in bids}

    def choose_action(self, observation: Observation) -> Action:
        actions = observation.legal_actions
        if not actions:
            raise ValueError("Agent needs a live observation for its own turn")
        probabilities = self.probabilities(observation)
        scores = [probabilities[a] if isinstance(a, Bid)
                  else 1 - probabilities[observation.current_bid] for a in actions]
        best = max(scores)
        return self._rng.choice([a for a, score in zip(actions, scores) if best - score <= 1e-12])


def _bid_rank(bid: Bid) -> int:
    # Ones q follow all non-one bids of quantity 2q.
    return 12 * bid.quantity + 7 if bid.face == 1 else 6 * bid.quantity + bid.face


def _unit_parameter(name: str, value: float) -> float:
    if not isfinite(value) or not 0 <= value <= 1:
        raise ValueError(f"{name} must be finite and between 0 and 1")
    return float(value)


class ConservativeAgent(ProbabilityAgent):
    """Make the smallest raise with truth probability >= min_probability.

    Challenge when no qualifying raise exists; on an opening with no such
    bid, fall back to the greedy probability policy. No forced illegal moves.
    """

    def __init__(self, seed=None, *, min_probability: float = 0.85):
        super().__init__(seed)
        self.min_probability = _unit_parameter("min_probability", min_probability)

    def choose_action(self, observation: Observation) -> Action:
        candidates = [a for a in observation.legal_actions if isinstance(a, Bid)
                      and naive_probability(observation, a) >= self.min_probability]
        if candidates:
            return min(candidates, key=_bid_rank)
        if Challenge() in observation.legal_actions:
            return Challenge()
        return super().choose_action(observation)


class AggressiveAgent(ProbabilityAgent):
    """Make the largest raise with truth probability >= min_probability.

    Trades immediate safety for bidding pressure. If none qualifies, use the
    original greedy policy, which may challenge or select a safer small bid.
    """

    def __init__(self, seed=None, *, min_probability: float = 0.4):
        super().__init__(seed)
        self.min_probability = _unit_parameter("min_probability", min_probability)

    def choose_action(self, observation: Observation) -> Action:
        candidates = [a for a in observation.legal_actions if isinstance(a, Bid)
                      and naive_probability(observation, a) >= self.min_probability]
        return max(candidates, key=_bid_rank) if candidates else super().choose_action(observation)


class BluffAgent(ProbabilityAgent):
    """Mix the greedy policy with plausible but likely-false raises.

    On eligible turns, bluff_rate selects a uniformly random bid whose truth
    probability lies in [min_truth, max_truth]. Preserve challenges with at
    least protect_challenge probability of success. This is a fixed heuristic,
    not a claim of optimal bluffing or opponent-specific adaptation.
    """

    def __init__(self, seed=None, *, bluff_rate: float = 0.2,
                 min_truth: float = 0.15, max_truth: float = 0.45,
                 protect_challenge: float = 0.85):
        super().__init__(seed)
        self.bluff_rate = _unit_parameter("bluff_rate", bluff_rate)
        self.min_truth = _unit_parameter("min_truth", min_truth)
        self.max_truth = _unit_parameter("max_truth", max_truth)
        self.protect_challenge = _unit_parameter("protect_challenge", protect_challenge)
        if not self.min_truth <= self.max_truth < 0.5:
            raise ValueError("Require min_truth <= max_truth < 0.5")

    def choose_action(self, observation: Observation) -> Action:
        if self.bluff_rate > 0 and observation.legal_actions:
            protected = (observation.current_bid is not None and
                         1 - naive_probability(observation, observation.current_bid) >= self.protect_challenge)
            candidates = [a for a in observation.legal_actions if isinstance(a, Bid)
                          and self.min_truth <= naive_probability(observation, a) <= self.max_truth]
            if not protected and candidates and self._rng.random() < self.bluff_rate:
                return self._rng.choice(candidates)
        return super().choose_action(observation)


@lru_cache(maxsize=6)
def hand_prior(n: int) -> tuple[tuple[tuple[int, ...], float], ...]:
    """Six-face histograms with multinomial weights (not uniform histograms)."""
    def compositions(left, slots):
        if slots == 1:
            yield (left,)
        else:
            for count in range(left + 1):
                for rest in compositions(left - count, slots - 1):
                    yield (count,) + rest
    return tuple((h, factorial(n) / (6**n * _factorial_product(h)))
                 for h in compositions(n, 6))


def _factorial_product(histogram):
    result = 1
    for n in histogram:
        result *= factorial(n)
    return result


def _hist_matches(histogram, face):
    return histogram[0] if face == 1 else histogram[0] + histogram[face - 1]


@lru_cache(maxsize=2048)
def _bid_likelihoods(n: int, total: int, previous: Bid | None, observed: Bid,
                     beta: float, bluff: float) -> tuple[float, ...]:
    """P(observed action | hand, preceding public bid), including action choice.

    Opponents softmax the same safety scores as ProbabilityAgent; a uniform
    mixture gives every legal move positive probability. The denominator spans
    ALL legal alternatives, including challenge, so forced raises aren't
    interpreted as freely chosen evidence for a particular face.
    """
    actions = legal_actions(total, previous)
    if observed not in actions:
        raise ValueError("History contains an illegal bid")
    likelihoods = []
    for histogram, _ in hand_prior(n):
        def probability(bid):
            return binomial_tail(total - n, bid.quantity - _hist_matches(histogram, bid.face), bid.face)
        weights = [exp(beta * ((probability(a) if isinstance(a, Bid)
                               else 1 - probability(previous)) - 1)) for a in actions]
        selected = exp(beta * (probability(observed) - 1))
        likelihoods.append((1 - bluff) * selected / sum(weights) + bluff / len(actions))
    return tuple(likelihoods)


class BayesianAgent(ProbabilityAgent):
    """Independent per-opponent hand posteriors from this round's calls.

    No learned parameters, cross-round hand memory, hidden state or knowledge
    of the opponents' actual classes. beta controls assumed safety preference;
    bluff is the assumed uniform-action mixture, not a direct bluff frequency.
    """

    def __init__(self, seed: int | None = None, *, beta: float = 8.0, bluff: float = 0.15):
        super().__init__(seed)
        if not isfinite(beta) or not 0 <= beta <= 100:
            raise ValueError("beta must be finite and between 0 and 100")
        if not isfinite(bluff) or not 0 < bluff <= 1:
            raise ValueError("bluff must be finite and in (0, 1]")
        self.beta, self.bluff = float(beta), float(bluff)

    def hand_posteriors(self, observation: Observation) -> dict[int, tuple[float, ...]]:
        """Weights aligned with hand_prior(count), rebuilt to avoid double counting.

        Counts are unchanged within a round. Our own calls are interventions,
        not additional evidence about someone else's hand. The assumed model
        depends only on the bidder's hand and observed preceding bid, so the
        posterior factorizes across opponents; strategic dependencies in real
        play are not represented by this assumption.
        """
        total = sum(observation.dice_counts)
        logs = {seat: [log(p) for _, p in hand_prior(observation.dice_counts[seat])]
                for seat in observation.active_players if seat != observation.player}
        previous = None
        for event in observation.history:
            if event.player in logs:
                likelihoods = _bid_likelihoods(observation.dice_counts[event.player], total,
                                               previous, event.bid, self.beta, self.bluff)
                logs[event.player] = [w + log(p) for w, p in zip(logs[event.player], likelihoods)]
            previous = event.bid
        result = {}
        for seat, weights in logs.items():
            peak = max(weights)
            weights = [exp(w - peak) for w in weights]
            normalizer = sum(weights)
            result[seat] = tuple(w / normalizer for w in weights)
        return result

    def probabilities(self, observation: Observation) -> dict[Bid, float]:
        posteriors = self.hand_posteriors(observation)
        tails = {}
        for face in range(1, 7):
            distribution = [1.0]
            for seat, weights in posteriors.items():
                n = observation.dice_counts[seat]
                marginal = [0.0] * (n + 1)
                for (histogram, _), weight in zip(hand_prior(n), weights):
                    marginal[_hist_matches(histogram, face)] += weight
                combined = [0.0] * (len(distribution) + n)
                for i, a in enumerate(distribution):
                    for j, b in enumerate(marginal):
                        combined[i + j] += a * b
                distribution = combined
            tail = [0.0] * (len(distribution) + 1)
            for i in range(len(distribution) - 1, -1, -1):
                tail[i] = min(1.0, tail[i + 1] + distribution[i])
            tails[face] = tail
        bids = [a for a in observation.legal_actions if isinstance(a, Bid)]
        if observation.current_bid is not None:
            bids.append(observation.current_bid)
        result = {}
        for bid in bids:
            needed = bid.quantity - matches(observation.own_dice, bid.face)
            tail = tails[bid.face]
            result[bid] = 1.0 if needed <= 0 else tail[needed] if needed < len(tail) else 0.0
        return result
