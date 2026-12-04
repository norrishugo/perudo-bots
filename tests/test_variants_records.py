from dataclasses import asdict, replace
import json
from pathlib import Path
import tempfile
import unittest

from perudo import Bid, Challenge, Game
from perudo.agents import (ConservativeAgent, AggressiveAgent, BluffAgent,
                           ProbabilityAgent, naive_probability)
from perudo.runner import compare, play_game
from perudo.records import replay_record


class VariantTests(unittest.TestCase):
    def setUp(self):
        self.view = Game(3, starter=0, seed=13).observe(0)

    def test_conservative_and_aggressive_extremes(self):
        # Independently sort the engine's legal raises using the implied order.
        rank = lambda b: 12*b.quantity+7 if b.face == 1 else 6*b.quantity+b.face
        for cls, threshold, extremum in [(ConservativeAgent, .85, min), (AggressiveAgent, .4, max)]:
            candidates = [a for a in self.view.legal_actions if isinstance(a, Bid)
                          and naive_probability(self.view, a) >= threshold]
            self.assertEqual(cls().choose_action(self.view), extremum(candidates, key=rank))

    def test_fallbacks_and_challenge_only(self):
        g = Game(starter=0, seed=1)
        g.step(0, Bid(10, 1))
        for cls in [ConservativeAgent, AggressiveAgent, BluffAgent]:
            self.assertEqual(cls().choose_action(g.observe(1)), Challenge())
            with self.assertRaises(ValueError):
                cls().choose_action(g.observe(0))
        # After a high bid no raise is certain from this hand alone.
        view = replace(self.view, own_dice=(2, 3, 4, 5, 6), current_bid=Bid(5, 6), current_bidder=2)
        self.assertEqual(ConservativeAgent(min_probability=1).choose_action(view), Challenge())
        self.assertEqual(AggressiveAgent(seed=8, min_probability=1).choose_action(view),
                         ProbabilityAgent(seed=8).choose_action(view))

    def test_zero_bluff_is_identical_to_baseline(self):
        a, b = BluffAgent(seed=9, bluff_rate=0), ProbabilityAgent(seed=9)
        self.assertEqual([a.choose_action(self.view) for _ in range(30)],
                         [b.choose_action(self.view) for _ in range(30)])

    def test_bluffs_are_in_probability_band_and_reproducible(self):
        agent = BluffAgent(seed=12, bluff_rate=1)
        actions = [agent.choose_action(self.view) for _ in range(40)]
        self.assertGreater(len(set(actions)), 1)
        for action in actions:
            self.assertIn(action, self.view.legal_actions)
            self.assertTrue(.15 <= naive_probability(self.view, action) <= .45)
        agent.reset(12)
        self.assertEqual(actions, [agent.choose_action(self.view) for _ in range(40)])

    def test_bluff_rate_and_protected_challenge(self):
        agent = BluffAgent(seed=21, bluff_rate=.2)
        count = sum(naive_probability(self.view, agent.choose_action(self.view)) < .5 for _ in range(2000))
        self.assertTrue(330 < count < 470)
        # Setting the protection threshold to zero disables the override on
        # every non-opening turn, while leaving the underlying policy intact.
        game = Game(starter=0, seed=1)
        game.step(0, Bid(1, 2))
        view = game.observe(1)
        self.assertEqual(BluffAgent(seed=3, bluff_rate=1, protect_challenge=0).choose_action(view),
                         ProbabilityAgent(seed=3).choose_action(view))

    def test_invalid_parameters(self):
        for cls in [ConservativeAgent, AggressiveAgent]:
            for value in [-1, 2, float('nan')]:
                with self.assertRaises(ValueError):
                    cls(min_probability=value)
        for kwargs in [{"bluff_rate": -1}, {"min_truth": .4, "max_truth": .2},
                       {"max_truth": .5}, {"protect_challenge": float('inf')}]:
            with self.assertRaises(ValueError):
                BluffAgent(**kwargs)


class RecordTests(unittest.TestCase):
    def test_record_replay_all_player_counts_and_no_behavior_change(self):
        with tempfile.TemporaryDirectory() as directory:
            for n in range(2, 6):
                agents = [cls() for cls in [ConservativeAgent, AggressiveAgent, BluffAgent,
                                            ProbabilityAgent, BluffAgent][:n]]
                path = Path(directory) / f'{n}.json'
                kwargs = dict(game_seed=19+n, agent_seeds=tuple(range(n)))
                result = play_game(agents, **kwargs, record_path=path)
                self.assertEqual(result, play_game(agents, **kwargs))
                self.assertEqual(replay_record(path), json.loads(json.dumps(asdict(result))))
                record = json.loads(path.read_text())
                self.assertEqual(len(record['moves']), result.actions)
                # RNG metadata is not used by archival replay.
                record['game_seed'] = -99
                record['agent_seeds'] = []
                path.write_text(json.dumps(record))
                self.assertEqual(replay_record(path)['winner'], result.winner)
                with self.assertRaises(FileExistsError):
                    play_game(agents, **kwargs, record_path=path)

    def test_reject_tampered_and_incomplete_records(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'game.json'
            play_game([ConservativeAgent(), BluffAgent()], game_seed=4,
                      agent_seeds=(2, 3), record_path=path)
            original = path.read_text()
            for variant in range(4):
                data = json.loads(original)
                if variant == 0:
                    data['moves'][0]['event']['player'] = 99
                elif variant == 1:
                    data['moves'].pop()
                elif variant == 2:
                    data['result']['actions'] += 1
                else:
                    data['record_version'] = 'future'
                path.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    replay_record(path)

    def test_comparison_archives_rotations_and_configurations(self):
        with tempfile.TemporaryDirectory() as directory:
            names = ['conservative', 'aggressive', 'bluff']
            report = compare(names, games=3, seed=12, records_dir=Path(directory))
            wins = [0, 0, 0]
            for index in range(3):
                path = Path(directory) / f'game_{index:05d}.json'
                result = replay_record(path)
                wins[(result['winner'] + index) % 3] += 1
                record = json.loads(path.read_text())
                self.assertEqual(record['agents'][0], report['agent_configurations'][index])
            self.assertEqual(wins, [r['wins'] for r in report['results']])
            with self.assertRaises(FileExistsError):
                compare(names, games=3, records_dir=Path(directory))


if __name__ == '__main__':
    unittest.main()
