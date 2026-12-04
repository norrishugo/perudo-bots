from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from perudo.checkpoints import ROOT, canonical_hash, freeze, load_policy
from perudo.engine import Game, RoundResult
from perudo.league import (MeasuredAgent, read_suite, regression, report_for, run,
                           schedule, summarize, validate_suite)
from perudo.agents import ProbabilityAgent


def suite():
    return {"format": "perudo-suite-1", "id": "test-v1", "split": "evaluation",
            "rules_version": "perudo-1.0", "seed": 4, "cycles": 2,
            "opponents": {"random": {"checkpoint": "test", "class": "RandomAgent", "parameters": {}}},
            "tables": [{"id": "duel", "opponents": ["random"]},
                       {"id": "triple", "opponents": ["random", "random"]}],
            "promotion": {"alpha": .05, "min_macro_gain": .02, "max_table_loss": .05}}


class ScheduleTests(unittest.TestCase):
    def test_balance_reproducibility_and_split_separation(self):
        s = suite()
        s['tables'] += [{'id': f'size-{n}', 'opponents': ['random']*(n-1)} for n in [4, 5]]
        jobs = list(schedule(s, 'candidate-a'))
        self.assertEqual(jobs, list(schedule(s, 'candidate-a')))
        seeds = {j['game_seed'] for j in jobs}
        self.assertEqual(len(seeds), len(jobs))
        self.assertTrue(seeds.isdisjoint({j['game_seed'] for j in schedule(s, 'candidate-b')}))
        for split in ['tuning', 'training']:
            changed = {**s, 'split': split}
            self.assertTrue(seeds.isdisjoint({j['game_seed'] for j in schedule(changed, 'candidate-a')}))
        for table in s['tables']:
            n = len(table['opponents'])+1
            subset = [j for j in jobs if j['table'] == table['id']]
            self.assertEqual(Counter((j['candidate_seat'], j['starter']) for j in subset),
                             Counter({(a,b):2 for a in range(n) for b in range(n)}))
            for job in subset:
                self.assertIsNone(job['lineup'][job['candidate_seat']])
                self.assertEqual(len(set(job['agent_seeds'])), n)

    def test_invalid_suites_and_locks(self):
        for change in [{'cycles':0}, {'split':'unknown'}, {'tables':[]},
                       {'tables':[{'id':'bad','opponents':['missing']}]},
                       {'promotion':{'alpha':0,'min_macro_gain':.02,'max_table_loss':.05}}]:
            with self.assertRaises(ValueError):
                validate_suite({**suite(), **change})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'suite.json'
            s = suite()
            path.write_text(json.dumps(s))
            Path(str(path)+'.sha256').write_text(canonical_hash(s))
            self.assertEqual(read_suite(path), s)
            s['cycles'] += 1
            path.write_text(json.dumps(s))
            with self.assertRaises(ValueError):
                read_suite(path)


class CheckpointTests(unittest.TestCase):
    def test_frozen_source_survives_live_policy_changes_and_detects_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            freeze('test', root)
            spec = {'checkpoint':'test','class':'ProbabilityAgent','parameters':{}}
            factory, manifest = load_policy(spec, root)
            view = Game(starter=0,seed=2).observe(0)
            with patch.object(ProbabilityAgent, 'choose_action', side_effect=RuntimeError('live changed')):
                self.assertIn(factory().choose_action(view), view.legal_actions)
            source = root/'test'/'agents.py'
            source.write_bytes(source.read_bytes()+b'\n# edit\n')
            with self.assertRaises(ValueError):
                load_policy(spec, root)
            with self.assertRaises(FileExistsError):
                freeze('test', root)
            with self.assertRaises(ValueError):
                freeze('../escape', root)

    def test_parameters_engine_and_class_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            freeze('test', root)
            for spec in [{'checkpoint':'../bad','class':'RandomAgent'},
                         {'checkpoint':'test','class':'Missing'},
                         {'checkpoint':'test','class':'BluffAgent','parameters':{'bluff_rate':2}},
                         {'checkpoint':'test','class':'RandomAgent','parameters':{'seed':2}}]:
                with self.assertRaises(ValueError):
                    load_policy(spec, root)
            manifest_path = root/'test'/'manifest.json'
            manifest = json.loads(manifest_path.read_text())
            manifest['engine_sha256'] = 'bad'
            manifest_path.write_text(json.dumps(manifest))
            with self.assertRaises(ValueError):
                load_policy({'checkpoint':'test','class':'RandomAgent'}, root)


class EvaluationTests(unittest.TestCase):
    def test_end_to_end_persistent_reports_and_reproduction(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            freeze('test', root/'checkpoints')
            s = suite()
            suite_path = root/'suite.json'
            suite_path.write_text(json.dumps(s))
            Path(str(suite_path)+'.sha256').write_text(canonical_hash(s))
            candidate = {'id':'probability-test','policy':{'checkpoint':'test','class':'ProbabilityAgent','parameters':{}}}
            path = root/'candidate.json'
            path.write_text(json.dumps(candidate))
            first = run(suite_path,path,root/'first',root/'checkpoints')
            second = run(suite_path,path,root/'second',root/'checkpoints')
            self.assertTrue(first['complete'])
            self.assertEqual(first['games'], 26)
            self.assertEqual(first['macro_win_rate'], second['macro_win_rate'])
            a = [json.loads(line) for line in (root/'first'/'games.jsonl').read_text().splitlines()]
            b = [json.loads(line) for line in (root/'second'/'games.jsonl').read_text().splitlines()]
            for left, right in zip(a,b):
                left.pop('decision_seconds')
                right.pop('decision_seconds')
                self.assertEqual(left,right)
                self.assertEqual(left['losses'],5-left['final_dice'])
                self.assertLessEqual(left['active_rounds'],left['rounds'])
            self.assertEqual(first['table_weights'], {'duel':.5,'triple':.5})
            with self.assertRaises(FileExistsError):
                run(suite_path,path,root/'first',root/'checkpoints')

    def test_metrics_stop_at_elimination(self):
        measured = MeasuredAgent(ProbabilityAgent(), 0)
        measured.reset(1)
        from perudo import Bid
        for number in range(1,7):
            event = RoundResult(number,0,1,Bid(1,1),(),0,False,
                                0 if number <= 5 else 1,number >= 5,1,None)
            measured.on_event(event)
        self.assertEqual(measured.active_rounds,5)
        self.assertEqual(measured.losses,5)


def fake_report(id, rates, n=20000):
    s = suite()
    return {'complete':True,'suite':s,'suite_sha256':canonical_hash(s),
            'opponent_manifests':{},'evaluation_code_sha256':{},'candidate':{'id':id},
            'tables':{name:{'games':n,'win_rate':rate} for name,rate in zip(['duel','triple'],rates)},
            'table_weights':{'duel':.5,'triple':.5}, 'macro_win_rate':sum(rates)/2}


class RegressionTests(unittest.TestCase):
    def test_promote_regression_and_inconclusive(self):
        base = fake_report('old',[.3,.3])
        self.assertEqual(regression(base,fake_report('new',[.5,.5]))['status'],'promote')
        changed = regression(base,fake_report('new',[0,.8]))
        self.assertEqual(changed['status'],'regression')
        self.assertIn('duel',changed['confirmed_regressions'])
        self.assertEqual(regression(fake_report('old',[.3,.3],20),
                                    fake_report('new',[.5,.5],20))['status'],'inconclusive')
        self.assertEqual(regression(base,fake_report('new',[.3,.3]))['status'],'inconclusive')

    def test_incompatible_reports_rejected(self):
        base = fake_report('old',[.3,.3])
        for field,value in [('suite_sha256','different'),('complete',False),
                            ('candidate',{'id':'old'}),('evaluation_code_sha256',{'different':True}),
                            ('opponent_manifests',{'changed':True})]:
            changed = fake_report('new',[.4,.4])
            changed[field] = value
            with self.assertRaises(ValueError):
                regression(base,changed)
        changed = fake_report('new',[.4,.4])
        changed['suite']['split'] = 'tuning'
        with self.assertRaises(ValueError):
            regression(base,changed)


if __name__ == '__main__':
    unittest.main()
