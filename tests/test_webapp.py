import http.client
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest

from perudo.engine import Bid, Challenge, Game
from perudo.webapp import App, AppError, Store, make_server


def settled(app, id, profile):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        view = app.view(profile, id)
        if not view['thinking']:
            return view
        time.sleep(.005)
    raise AssertionError('Bots did not finish in time')


class AppTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name)/'test.sqlite3'
        self.app = App(self.path)
        self.profile = self.app.store.save_profile('Alice')['id']

    def tearDown(self):
        self.app.close()
        self.temp.cleanup()

    def test_profiles_persist_rename_and_uniqueness(self):
        self.assertEqual(self.app.store.profile(self.profile)['name'], 'Alice')
        with self.assertRaises(AppError):
            self.app.store.save_profile('  ALICE ')
        self.app.store.save_profile('Alicia', self.profile)
        other = Store(self.path)
        try:
            self.assertEqual(other.profile(self.profile)['name'], 'Alicia')
        finally:
            other.db.close()
        for name in ['', 'x'*25, None]:
            with self.assertRaises(AppError):
                self.app.store.save_profile(name)

    def test_private_view_and_illegal_or_duplicate_actions(self):
        id = self.app.create(self.profile, ['probability'], seed=4, starter=0)
        view = self.app.view(self.profile,id)
        serialized = json.dumps(view)
        self.assertNotIn('game_seed', serialized)
        self.assertNotIn('agent_seeds', serialized)
        self.assertNotIn('revealed_dice', serialized)
        self.assertEqual(len(view['own_dice']),5)
        with self.assertRaises(ValueError):
            self.app.mutate(self.profile,id,0,'action',{'type':'Bid','quantity':100,'face':2})
        self.assertEqual(self.app.view(self.profile,id)['revision'],0)
        self.app.mutate(self.profile,id,0,'action',{'type':'Bid','quantity':10,'face':1})
        with self.assertRaises(AppError):
            self.app.mutate(self.profile,id,0,'action',{'type':'Bid','quantity':1,'face':2})
        with self.assertRaises(AppError):
            self.app.create(self.profile,['random'])
        other=self.app.store.save_profile('Bob')['id']
        with self.assertRaises(AppError):
            self.app.view(other,id)

    def test_reveal_hides_fresh_hand_until_continue(self):
        id = self.app.create(self.profile,['random'],starter=0)
        live = self.app.games[id]
        live.game = Game(starter=0,roller=lambda counts,round:tuple((2 if round==1 else 6,)*n for n in counts))
        self.app.mutate(self.profile,id,0,'action',{'type':'Bid','quantity':10,'face':1})
        view = settled(self.app,id,self.profile)
        self.assertEqual(view['phase'],'reveal')
        self.assertEqual(view['own_dice'],(2,)*5)
        self.assertEqual(live.game.observe(0).own_dice,(6,)*4)
        self.assertEqual(view['legal_actions'],[])
        self.assertEqual(view['history'],[])
        self.app.mutate(self.profile,id,view['revision'],'continue')
        self.assertEqual(self.app.view(self.profile,id)['own_dice'],(6,)*4)

    def test_elimination_fast_forward_completes_and_counts_once(self):
        id=self.app.create(self.profile,['random','random'],seed=19,starter=0)
        for _ in range(100):
            v=settled(self.app,id,self.profile)
            if v['phase']=='completed':
                break
            if v['phase']=='reveal':
                self.app.mutate(self.profile,id,v['revision'],'continue')
            else:
                self.assertEqual(v['current_player'],0)
                self.app.mutate(self.profile,id,v['revision'],'action',
                                {'type':'Bid','quantity':sum(p['dice'] for p in v['players']),'face':1})
        else:
            self.fail('Game never completed')
        self.assertEqual(v['players'][0]['dice'],0)
        self.assertIsNotNone(v['winner'])
        stats=self.app.store.stats(self.profile)
        self.assertEqual((stats['games'],stats['wins'],stats['abandoned']),(1,0,0))
        self.assertEqual(sum(b['games'] for b in stats['bots']),2)
        self.assertEqual(sum(b['wins'] for b in stats['bots']),1)
        self.app.store.finish(self.app.games[id],'completed')
        self.assertEqual(self.app.store.stats(self.profile)['games'],1)
        # The local archive is compatible with the existing replay verifier.
        from perudo.records import replay_record
        archive=self.app.store.db.execute('SELECT archive FROM games WHERE id=?',(id,)).fetchone()[0]
        path=Path(self.temp.name)/'game.json'
        path.write_text(archive)
        self.assertEqual(replay_record(path)['winner'],v['winner'])

    def test_human_win_and_challenge_stats(self):
        id=self.app.create(self.profile,['random'],seed=2,starter=0)
        live=self.app.games[id]
        # Directly apply verified engine actions under the app lock to force a
        # human win without requiring any particular random bot strategy.
        with live.lock:
            live.game=Game(starter=1,roller=lambda counts,r:tuple((2,)*n for n in counts))
            for _ in range(5):
                live.phase='playing'
                self.app.advance(live,1,Bid(sum(live.game.observe(0).dice_counts),1))
                self.app.advance(live,0,Challenge())
        view=self.app.view(self.profile,id)
        self.assertEqual((view['phase'],view['winner']),('completed',0))
        stats=self.app.store.stats(self.profile)
        self.assertEqual((stats['games'],stats['wins'],stats['challenges'],stats['correct']),(1,1,5,5))

    def test_abandon_and_restart_interruption(self):
        id=self.app.create(self.profile,['random'],seed=3,starter=0)
        self.app.mutate(self.profile,id,0,'abandon')
        stats=self.app.store.stats(self.profile)
        self.assertEqual((stats['games'],stats['abandoned']),(0,1))
        with self.assertRaises(AppError):
            self.app.mutate(self.profile,id,1,'abandon')
        id2=self.app.create(self.profile,['random'],starter=0)
        self.app.close()
        self.app=App(self.path)
        stats=self.app.store.stats(self.profile)
        self.assertEqual((stats['games'],stats['abandoned'],stats['interrupted']),(0,2,1))
        self.assertFalse(self.app.current)


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.app=App(Path(self.temp.name)/'test.db')
        self.server=make_server(self.app)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.cookie=''

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.app.close()
        self.temp.cleanup()

    def request(self,path,data=None,headers=None):
        connection=http.client.HTTPConnection('127.0.0.1',self.server.server_port)
        h={'Cookie':self.cookie}
        if data is not None:
            h['Content-Type']='application/json'
        h.update(headers or {})
        connection.request('POST' if data is not None else 'GET',path,json.dumps(data) if data is not None else None,h)
        response=connection.getresponse()
        if response.getheader('Set-Cookie'):
            self.cookie=response.getheader('Set-Cookie').split(';')[0]
        payload=response.read()
        status=response.status
        connection.close()
        return status,payload

    def test_http_flow_csrf_and_refresh(self):
        status,body=self.request('/api/bootstrap')
        csrf=json.loads(body)['csrf']
        self.assertEqual(status,200)
        self.assertEqual(self.request('/api/profiles',{'name':'Alice'})[0],403)
        headers={'X-CSRF-Token':csrf}
        self.assertEqual(self.request('/api/profiles',{'name':'Alice'},{**headers,'Origin':'http://evil.example'})[0],403)
        status,body=self.request('/api/profiles',{'name':'Alice'},headers)
        id=json.loads(body)['id']
        self.assertEqual(status,201)
        self.assertEqual(self.request('/api/select',{'id':id},headers)[0],200)
        status,body=self.request('/api/games',{'bots':['random']},headers)
        self.assertEqual(status,201)
        game_id=json.loads(body)['id']
        status,body=self.request('/api/bootstrap')
        self.assertEqual(json.loads(body)['game_id'],game_id)
        self.assertEqual(self.request('/api/stats')[0],200)
        self.assertEqual(self.request('/api/bootstrap',headers={'Host':'evil.example'})[0],403)
        self.assertEqual(self.request('/')[0],200)
        self.assertEqual(self.request('/../webapp.py')[0],404)
        self.assertEqual(self.request('/app.js')[0],200)


if __name__=='__main__':
    unittest.main()
