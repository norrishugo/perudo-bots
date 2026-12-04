from dataclasses import replace
from itertools import product
from math import exp
import unittest

from perudo import Bid, BidEvent, Challenge, Game, RoundResult
from perudo.agents import (
    BayesianAgent, ProbabilityAgent, RandomAgent, hand_prior, naive_probability,
)
from perudo.runner import compare, play_game


def small_view(own=(2,), opponent_count=1, history=()):
    view = Game(2, starter=0, seed=1).observe(0)
    return replace(view, own_dice=own, dice_counts=(len(own), opponent_count),
                   history=history, current_bid=history[-1].bid if history else None,
                   current_bidder=history[-1].player if history else None)


class ProbabilityTests(unittest.TestCase):
    def test_binomial_matches_enumerated_dice(self):
        for own in [(1,), (2, 6), (1, 1, 3)]:
            for n in range(1, 4):
                view = small_view(own, n)
                rolls = list(product(range(1, 7), repeat=n))
                for face in range(1, 7):
                    for q in range(1, len(own) + n + 1):
                        true = sum(sum(d == face or (face != 1 and d == 1)
                                       for d in own + roll) >= q for roll in rolls)
                        self.assertAlmostEqual(naive_probability(view, Bid(q, face)), true / len(rolls))

    def test_agent_challenges_impossible_claim(self):
        view = small_view((2,), 1, (BidEvent(1, 1, Bid(2, 1)),))
        for agent in [ProbabilityAgent(), BayesianAgent()]:
            self.assertEqual(agent.choose_action(view), Challenge())

    def test_probability_agent_does_not_challenge_certain_bid(self):
        view = small_view((1, 2), 1, (BidEvent(1, 1, Bid(1, 2)),))
        action = ProbabilityAgent(seed=2).choose_action(view)
        self.assertIsInstance(action, Bid)
        self.assertAlmostEqual(naive_probability(view, action), 1)

    def test_naive_ignores_calls(self):
        view = small_view((2,), 2)
        changed = replace(view, history=(BidEvent(1, 1, Bid(2, 6)),))
        self.assertEqual(naive_probability(view, Bid(2, 6)), naive_probability(changed, Bid(2, 6)))


class BayesianTests(unittest.TestCase):
    def test_multinomial_prior(self):
        for n in range(6):
            prior = hand_prior(n)
            self.assertAlmostEqual(sum(p for _, p in prior), 1)
            self.assertTrue(all(sum(h) == n for h, _ in prior))
        prior = dict(hand_prior(2))
        self.assertAlmostEqual(prior[(2, 0, 0, 0, 0, 0)], 1/36)
        self.assertAlmostEqual(prior[(1, 1, 0, 0, 0, 0)], 2/36)

    def test_no_evidence_recovers_binomial_in_multiplayer(self):
        for players in range(2, 6):
            view = Game(players, seed=players, starter=0).observe(0)
            inferred = BayesianAgent().probabilities(view)
            for bid, p in ProbabilityAgent().probabilities(view).items():
                self.assertAlmostEqual(inferred[bid], p)

    def test_exact_one_die_bayes_update_including_action_denominator(self):
        event = BidEvent(1, 1, Bid(1, 6))
        view = small_view((2,), 1, (event,))
        beta, bluff = 3.0, 0.2
        agent = BayesianAgent(beta=beta, bluff=bluff)
        # Independent enumeration: opponent has one die; its other die is
        # unknown to it. All twelve opening bids contribute to normalization.
        likelihood = {}
        for die in range(1, 7):
            scores = {}
            for q in [1, 2]:
                for face in range(1, 7):
                    p = sum(sum(d == face or (face != 1 and d == 1) for d in (die, unseen)) >= q
                            for unseen in range(1, 7)) / 6
                    scores[(q, face)] = exp(beta * p)
            likelihood[die] = (1-bluff)*scores[(1, 6)]/sum(scores.values()) + bluff/12
        posterior = agent.hand_posteriors(view)[1]
        for (histogram, _), p in zip(hand_prior(1), posterior):
            die = histogram.index(1) + 1
            self.assertAlmostEqual(p, likelihood[die]/sum(likelihood.values()))

    def test_calls_shift_beliefs_and_uniform_model_does_not(self):
        game = Game(starter=1, seed=7)
        game.step(1, Bid(4, 6))
        view = game.observe(0)
        prior_view = replace(view, history=())
        agent = BayesianAgent()
        def expected_matches(weights):
            return sum((h[0] + h[5]) * p for (h, _), p in zip(hand_prior(5), weights))
        self.assertGreater(expected_matches(agent.hand_posteriors(view)[1]),
                           expected_matches(agent.hand_posteriors(prior_view)[1]))
        for kwargs in [{"bluff": 1}, {"beta": 0}]:
            uninformative = BayesianAgent(**kwargs)
            for p, (_, prior) in zip(uninformative.hand_posteriors(view)[1], hand_prior(5)):
                self.assertAlmostEqual(p, prior)

    def test_no_double_counting_own_calls_or_previous_rounds(self):
        agent = BayesianAgent()
        game = Game(3, starter=0, seed=9)
        game.step(0, Bid(2, 3))
        view = game.observe(0)
        for seat, weights in agent.hand_posteriors(view).items():
            for p, (_, prior) in zip(weights, hand_prior(5)):
                self.assertAlmostEqual(p, prior)
        event = game.step(1, Bid(3, 3))
        view = game.observe(0)
        before = agent.hand_posteriors(view)
        agent.on_event(event)
        agent.on_event(event)
        self.assertEqual(before, agent.hand_posteriors(view))
        # Opponent 2 did not bid, so its prior is unchanged.
        for p, (_, prior) in zip(before[2], hand_prior(5)):
            self.assertAlmostEqual(p, prior)
        result = game.step(2, Challenge())
        agent.on_event(result)
        fresh = game.observe(0)
        for seat, weights in agent.hand_posteriors(fresh).items():
            for p, (_, prior) in zip(weights, hand_prior(fresh.dice_counts[seat])):
                self.assertAlmostEqual(p, prior)

    def test_posterior_normalization_with_conflicting_calls(self):
        view = small_view((2,), 2, (
            BidEvent(1, 1, Bid(1, 6)), BidEvent(1, 0, Bid(2, 2)),
            BidEvent(1, 1, Bid(2, 5)), BidEvent(1, 0, Bid(2, 6)),
            BidEvent(1, 1, Bid(3, 1))))
        agent = BayesianAgent(beta=100, bluff=0.001)
        weights = agent.hand_posteriors(view)[1]
        self.assertAlmostEqual(sum(weights), 1)
        self.assertTrue(all(p > 0 for p in weights))
        self.assertTrue(all(0 <= p <= 1 for p in agent.probabilities(view).values()))

    def test_invalid_model_parameters(self):
        for kwargs in [{"beta": -1}, {"beta": float('nan')}, {"beta": 101},
                       {"bluff": 0}, {"bluff": 1.1}, {"bluff": float('inf')}]:
            with self.assertRaises(ValueError):
                BayesianAgent(**kwargs)


class RunnerTests(unittest.TestCase):
    def test_all_agents_legal_reproducible_and_reject_inactive_views(self):
        view = Game(2, starter=0, seed=2).observe(0)
        for cls in [RandomAgent, ProbabilityAgent, BayesianAgent]:
            agent = cls()
            agent.reset(17)
            sequence = [agent.choose_action(view) for _ in range(10)]
            agent.reset(17)
            self.assertEqual(sequence, [agent.choose_action(view) for _ in range(10)])
            self.assertTrue(all(a in view.legal_actions for a in sequence))
            for invalid in [replace(view, current_player=1), replace(view, winner=0)]:
                with self.assertRaises(ValueError):
                    agent.choose_action(invalid)

    def test_uniform_random_includes_every_legal_move(self):
        view = small_view((2,), 1, (BidEvent(1, 1, Bid(1, 6)),))
        agent = RandomAgent(seed=1)
        counts = dict.fromkeys(view.legal_actions, 0)
        for _ in range(10000):
            counts[agent.choose_action(view)] += 1
        target = 10000 / len(counts)
        self.assertTrue(all(abs(n - target) < target * 0.15 for n in counts.values()))

    def test_full_games_all_player_counts_and_reuse(self):
        classes = [RandomAgent, ProbabilityAgent, BayesianAgent, ProbabilityAgent, RandomAgent]
        for n in range(2, 6):
            agents = [cls() for cls in classes[:n]]
            kwargs = dict(game_seed=30+n, agent_seeds=tuple(range(n)))
            first = play_game(agents, **kwargs)
            self.assertEqual(first, play_game(agents, **kwargs))
            self.assertIn(first.winner, range(n))
            self.assertEqual(sum(c > 0 for c in first.final_counts), 1)
            self.assertEqual(first.rounds, 5*n - sum(first.final_counts))

    def test_public_event_delivery_and_bad_agent_failure(self):
        class Recorder(RandomAgent):
            def reset(self, seed):
                super().reset(seed)
                self.events = []
            def on_event(self, event):
                self.events.append(event)
        agents = [Recorder(), Recorder()]
        result = play_game(agents, game_seed=1, agent_seeds=(2, 3))
        self.assertEqual(agents[0].events, agents[1].events)
        self.assertEqual(len(agents[0].events), result.actions)
        self.assertIsInstance(agents[0].events[-1], RoundResult)
        class Broken(RandomAgent):
            def choose_action(self, observation):
                return "invalid"
        with self.assertRaises(ValueError):
            play_game([Broken(), Recorder()], game_seed=1, agent_seeds=(2, 3), starter=0)
        shared = RandomAgent()
        with self.assertRaises(ValueError):
            play_game([shared, shared], game_seed=1, agent_seeds=(2, 3))

    def test_comparison_counts_and_seed_reproducibility(self):
        a = compare(["random", "probability"], games=6, seed=5)
        b = compare(["random", "probability"], games=6, seed=5)
        a.pop("seconds")
        b.pop("seconds")
        self.assertEqual(a, b)
        self.assertEqual(sum(r["wins"] for r in a["results"]), 6)
        with self.assertRaises(ValueError):
            compare(["random", "bayesian"], games=3)


if __name__ == "__main__":
    unittest.main()
