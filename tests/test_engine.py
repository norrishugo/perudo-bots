import dataclasses
import random
import unittest

from perudo import Bid, Challenge, Game, IllegalAction, RoundResult, legal_actions


def twos(counts, round_number):
    return tuple((2,) * count for count in counts)


class BiddingTests(unittest.TestCase):
    def test_transition_examples(self):
        cases = [
            (Bid(5, 4), Bid(3, 1), True),
            (Bid(5, 4), Bid(2, 1), False),
            (Bid(6, 4), Bid(3, 1), True),
            (Bid(6, 4), Bid(2, 1), False),
            (Bid(3, 1), Bid(7, 2), True),
            (Bid(3, 1), Bid(6, 6), False),
            (Bid(3, 1), Bid(4, 1), True),
            (Bid(3, 1), Bid(3, 1), False),
            (Bid(3, 6), Bid(4, 2), True),
            (Bid(3, 3), Bid(3, 4), True),
            (Bid(3, 3), Bid(3, 2), False),
            (Bid(3, 3), Bid(2, 6), False),
        ]
        for previous, candidate, expected in cases:
            with self.subTest(previous=previous, candidate=candidate):
                self.assertEqual(candidate in legal_actions(10, previous), expected)

    def test_exhaustive_bidding_against_independent_total_order(self):
        # Ones q sit immediately after non-one quantity 2q and before 2q+1.
        # This also proves raises cannot cycle, despite quantities decreasing.
        def rank(b):
            return 12 * b.quantity + 7 if b.face == 1 else 6 * b.quantity + b.face

        for total in range(1, 26):
            openings = legal_actions(total)
            self.assertEqual(len(openings), total * 6)
            self.assertNotIn(Challenge(), openings)
            for previous in openings:
                expected = {b for b in openings if rank(b) > rank(previous)}
                expected.add(Challenge())
                self.assertEqual(set(legal_actions(total, previous)), expected)

    def test_only_challenge_after_maximum_ones(self):
        self.assertEqual(legal_actions(10, Bid(10, 1)), (Challenge(),))

    def test_malformed_values(self):
        for q, face in [(0, 1), (-1, 2), (1, 0), (1, 7), (True, 2), (1.0, 2), (1, False)]:
            with self.subTest(q=q, face=face), self.assertRaises(ValueError):
                Bid(q, face)
        for total in [0, 26, True, 2.5]:
            with self.assertRaises(ValueError):
                legal_actions(total)
        with self.assertRaises(ValueError):
            legal_actions(5, Bid(6, 2))


class GameTests(unittest.TestCase):
    def test_initialization_and_random_starter(self):
        starters = set()
        for seed in range(50):
            g = Game(5, seed=seed)
            obs = g.observe(0)
            self.assertEqual(obs.dice_counts, (5,) * 5)
            self.assertEqual(len(obs.own_dice), 5)
            self.assertTrue(all(1 <= d <= 6 for d in obs.own_dice))
            starters.add(g.current_player)
        self.assertEqual(starters, set(range(5)))
        for players in [1, 6, True, 2.0]:
            with self.assertRaises(ValueError):
                Game(players)
        for starter in [-1, 2, True, 0.5]:
            with self.assertRaises(ValueError):
                Game(2, starter=starter)

    def test_equality_wild_ones_and_ones_only(self):
        hands = ((1, 2, 3, 4, 5), (1, 2, 3, 4, 6))
        def roller(counts, round_number):
            return hands if round_number == 1 else twos(counts, round_number)
        for bid, matches, true in [(Bid(4, 2), 4, True), (Bid(5, 2), 4, False),
                                    (Bid(2, 1), 2, True), (Bid(3, 1), 2, False)]:
            with self.subTest(bid=bid):
                g = Game(starter=0, roller=roller)
                g.step(0, bid)
                result = g.step(1, Challenge())
                self.assertEqual(result.matching_dice, matches)
                self.assertEqual(result.bid_true, true)
                self.assertEqual(result.loser, 1 if true else 0)
                self.assertEqual(result.revealed_dice, hands)
                self.assertEqual(g.current_player, result.loser)
                self.assertEqual(sum(g.observe(0).dice_counts), 9)
                self.assertEqual(g.observe(0).round_number, 2)

    def test_turn_order_wraps(self):
        g = Game(3, starter=2)
        g.step(2, Bid(1, 2))
        self.assertEqual(g.current_player, 0)
        g.step(0, Bid(1, 3))
        self.assertEqual(g.current_player, 1)

    def test_elimination_skip_and_terminal(self):
        calls = []
        def roller(counts, number):
            calls.append((counts, number))
            return twos(counts, number)
        g = Game(3, starter=1, roller=roller)
        for loser in [1, 2]:
            for loss in range(5):
                self.assertEqual(g.current_player, loser)
                g.step(loser, Bid(1, 1))  # Always false: all dice are twos.
                result = g.step(g.current_player, Challenge())
                self.assertEqual(result.loser, loser)
                self.assertEqual(result.eliminated, loss == 4)
            self.assertEqual(g.observe(loser).own_dice, ())
            self.assertEqual(g.legal_actions(loser), ())
            if loser == 1:
                self.assertEqual(result.next_starter, 2)
                self.assertEqual(g.observe(0).active_players, (0, 2))
        self.assertTrue(g.terminal)
        self.assertEqual(g.winner, 0)
        self.assertIsNone(g.current_player)
        self.assertIsNone(result.next_starter)
        self.assertEqual(result.winner, 0)
        self.assertEqual(g.observe(0).dice_counts, (5, 0, 0))
        self.assertEqual(len(calls), 10)  # No reroll after the tenth, final loss.
        self.assertEqual(g.legal_actions(), ())
        self.assertEqual(g.observe(0).legal_actions, ())
        with self.assertRaises(IllegalAction):
            g.step(0, Bid(1, 2))

    def test_one_die_still_has_wild_ones(self):
        def roller(counts, number):
            return twos(counts, number) if number < 5 else tuple((1,) * n for n in counts)
        g = Game(starter=0, roller=roller)
        for _ in range(4):
            g.step(0, Bid(1, 1))
            g.step(1, Challenge())
        self.assertEqual(g.observe(0).dice_counts, (1, 5))
        g.step(0, Bid(6, 6))
        result = g.step(1, Challenge())
        self.assertTrue(result.bid_true)
        self.assertEqual(result.matching_dice, 6)

    def test_invalid_moves_leave_state_and_random_stream_unchanged(self):
        g, control = Game(seed=7, starter=0), Game(seed=7, starter=0)
        invalid = [(0, Challenge()), (1, Bid(1, 1)), (0, Bid(11, 2)), (0, "calza")]
        for player, action in invalid:
            before = tuple(g.observe(i) for i in range(2))
            with self.assertRaises(IllegalAction):
                g.step(player, action)
            self.assertEqual(before, tuple(g.observe(i) for i in range(2)))
        for engine in [g, control]:
            engine.step(0, Bid(2, 3))
        with self.assertRaises(IllegalAction):
            g.step(1, Bid(2, 2))
        self.assertEqual(g.step(1, Challenge()), control.step(1, Challenge()))
        self.assertEqual(g.observe(0), control.observe(0))
        for bad_seat in [-1, 2, True, 1.0]:
            with self.assertRaises(ValueError):
                g.observe(bad_seat)

    def test_observation_privacy_and_round_history(self):
        g = Game(starter=0, roller=twos)
        initial = g.observe(0)
        event = g.step(0, Bid(1, 1))
        current = g.observe(1)
        self.assertEqual(current.history, (event,))
        self.assertEqual(initial.history, ())
        self.assertEqual(g.observe(0).legal_actions, ())
        self.assertEqual(current.legal_actions, g.legal_actions())
        with self.assertRaises(dataclasses.FrozenInstanceError):
            current.player = 0
        self.assertEqual(set(dataclasses.asdict(current)), {
            "rules_version", "player", "own_dice", "dice_counts", "active_players",
            "current_player", "round_number", "current_bid", "current_bidder", "history", "winner",
        })
        result = g.step(1, Challenge())
        self.assertEqual(result.revealed_dice, ((2,) * 5,) * 2)
        for seat in range(2):
            fresh = g.observe(seat)
            self.assertEqual(fresh.history, ())
            self.assertIsNone(fresh.current_bid)
            self.assertIsNone(fresh.current_bidder)
        self.assertEqual(current.history, (event,))  # Old snapshots are not mutated.

    def test_hidden_hands_do_not_affect_observation_or_legal_actions(self):
        a = Game(starter=0, roller=lambda c, r: ((2,) * 5, (1,) * 5))
        b = Game(starter=0, roller=lambda c, r: ((2,) * 5, (6,) * 5))
        self.assertEqual(a.observe(0), b.observe(0))
        a.step(0, Bid(5, 2))
        b.step(0, Bid(5, 2))
        self.assertEqual(a.observe(0), b.observe(0))
        self.assertEqual(a.legal_actions(), b.legal_actions())

    def test_bad_rolls_rejected_before_challenge_commit(self):
        for hands in [((2,), (2,)), ((7,) * 5,) * 2, ((True,) * 5,) * 2]:
            with self.assertRaises(ValueError):
                Game(roller=lambda c, r: hands)
        def broken(counts, number):
            return twos(counts, number) if number == 1 else ((), ())
        g = Game(starter=0, roller=broken)
        g.step(0, Bid(1, 1))
        before = tuple(g.observe(i) for i in range(2))
        with self.assertRaises(ValueError):
            g.step(1, Challenge())
        self.assertEqual(before, tuple(g.observe(i) for i in range(2)))

    def test_generated_games_invariants_and_seeded_replay(self):
        for players in range(2, 6):
            for seed in range(100):
                g, replay = Game(players, seed=seed), Game(players, seed=seed)
                rng = random.Random(seed + 1000)
                steps = 0
                while not g.terminal:
                    seat = g.current_player
                    before = g.observe(seat)
                    self.assertEqual(before, replay.observe(seat))
                    action = rng.choice(before.legal_actions)
                    event = g.step(seat, action)
                    self.assertEqual(event, replay.step(seat, action))
                    after = g.observe(seat)
                    loss = 1 if isinstance(event, RoundResult) else 0
                    self.assertEqual(sum(after.dice_counts), sum(before.dice_counts) - loss)
                    self.assertTrue(all(0 <= n <= 5 for n in after.dice_counts))
                    self.assertEqual(len(after.own_dice), after.dice_counts[seat])
                    if not g.terminal:
                        self.assertIn(g.current_player, after.active_players)
                    steps += 1
                    self.assertLess(steps, 4000)  # Strict raises and die loss bound games.
                self.assertEqual(g.winner, replay.winner)
                self.assertEqual(len(g.observe(0).active_players), 1)


if __name__ == "__main__":
    unittest.main()
