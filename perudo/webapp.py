"""Local browser app: python -m perudo.webapp. No third-party dependencies."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import sqlite3
import threading
from urllib.parse import urlsplit
import uuid

from .engine import Bid, Challenge, Game, RoundResult, RULES_VERSION
from .records import action_data, agent_data, event_data
from .runner import FACTORIES

STATIC = Path(__file__).with_name('web')
DEFAULT_DATA = Path(__file__).resolve().parent.parent / 'local_data'
BOT_INFO = {
    'random': ('Random', 'Unpredictable legal moves. A gentle place to start.'),
    'probability': ('Probability', 'Plays the odds using its own dice.'),
    'bayesian': ('Bayesian', 'Reads the calls to infer other players’ dice.'),
    'conservative': ('Conservative', 'Prefers small, well-supported raises.'),
    'aggressive': ('Aggressive', 'Pushes the bid higher and takes more risks.'),
    'bluff': ('Bluff', 'Mixes probability play with plausible bluffs.'),
}


class AppError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def now():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript('''
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS profiles (
              id TEXT PRIMARY KEY, name TEXT NOT NULL, name_key TEXT UNIQUE NOT NULL, created TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS games (
              id TEXT PRIMARY KEY, profile_id TEXT NOT NULL REFERENCES profiles(id),
              created TEXT NOT NULL, ended TEXT, status TEXT NOT NULL, reason TEXT,
              participants TEXT NOT NULL, winner INTEGER, challenges INTEGER NOT NULL DEFAULT 0,
              correct INTEGER NOT NULL DEFAULT 0, archive TEXT);
        ''')
        # No live-state restore yet. Keep interrupted games visible and distinct.
        with self.db:
            self.db.execute("UPDATE games SET status='abandoned', reason='service_restart', ended=? WHERE status='active'", (now(),))

    def profiles(self):
        with self.lock:
            return [dict(row) for row in self.db.execute('SELECT id,name FROM profiles ORDER BY name_key')]

    def profile(self, id):
        with self.lock:
            row = self.db.execute('SELECT id,name FROM profiles WHERE id=?', (id,)).fetchone()
        if row is None:
            raise AppError('Choose a local profile first.', 404)
        return dict(row)

    def save_profile(self, name, id=None):
        if not isinstance(name, str):
            raise AppError('Enter a username.')
        name = ' '.join(name.split())
        if not 1 <= len(name) <= 24 or any(ord(c) < 32 for c in name):
            raise AppError('Use a username of 1–24 characters.')
        with self.lock, self.db:
            try:
                if id:
                    self.profile(id)
                    self.db.execute('UPDATE profiles SET name=?,name_key=? WHERE id=?', (name, name.casefold(), id))
                else:
                    id = uuid.uuid4().hex
                    self.db.execute('INSERT INTO profiles VALUES (?,?,?,?)', (id, name, name.casefold(), now()))
            except sqlite3.IntegrityError:
                raise AppError('That username is already in use.', 409) from None
        return self.profile(id)

    def start(self, id, profile, participants):
        with self.lock, self.db:
            self.db.execute('INSERT INTO games(id,profile_id,created,status,participants) VALUES (?,?,?,?,?)',
                            (id, profile, now(), 'active', json.dumps(participants)))

    def finish(self, live, status, reason=None):
        with self.lock, self.db:
            self.db.execute('''UPDATE games SET ended=?,status=?,reason=?,winner=?,challenges=?,correct=?,archive=?
                               WHERE id=? AND status='active' ''',
                            (now(), status, reason, live.game.winner if status == 'completed' else None,
                             live.challenges, live.correct, json.dumps(live.archive), live.id))

    def stats(self, profile):
        self.profile(profile)
        with self.lock:
            rows = [dict(r) for r in self.db.execute(
                'SELECT id,created,ended,status,reason,participants,winner,challenges,correct FROM games WHERE profile_id=? ORDER BY created DESC', (profile,))]
        for row in rows:
            row['participants'] = json.loads(row['participants'])
        complete = [r for r in rows if r['status'] == 'completed']
        def summary(group):
            challenges = sum(r['challenges'] for r in group)
            return {'games': len(group), 'wins': sum(r['winner'] == 0 for r in group),
                    'challenges': challenges, 'correct': sum(r['correct'] for r in group)}
        counts, lineups, bots = {}, {}, {}
        for row in complete:
            n = len(row['participants'])
            counts.setdefault(n, []).append(row)
            names = ', '.join(sorted(p['kind'] for p in row['participants'][1:]))
            lineups.setdefault(names, []).append(row)
            for seat, p in enumerate(row['participants'][1:], 1):
                key = (p['kind'], p['version'])
                bucket = bots.setdefault(key, {'name': p['label'].rsplit(' · ', 1)[0], 'version': p['version'], 'games': 0, 'wins': 0})
                bucket['games'] += 1
                bucket['wins'] += row['winner'] == seat
        return {**summary(complete), 'abandoned': sum(r['status'] == 'abandoned' for r in rows),
                'interrupted': sum(r['reason'] == 'service_restart' for r in rows),
                'by_players': {str(k): summary(v) for k, v in counts.items()},
                'by_lineup': {k: summary(v) for k, v in lineups.items()},
                'bots': list(bots.values()), 'recent': rows[:20]}


class LiveGame:
    def __init__(self, profile, kinds, seed=None, starter=None):
        self.id = uuid.uuid4().hex
        self.profile_id = profile['id']
        self.lock = threading.RLock()
        self.revision = 0
        self.phase = 'playing'
        self.reveal = None
        self.error = None
        self.thinking = False
        self.challenges = self.correct = 0
        game_seed = secrets.randbits(128) if seed is None else seed
        self.game = Game(len(kinds) + 1, seed=game_seed, starter=starter)
        self.agents = [None] + [FACTORIES[k]() for k in kinds]
        seeds = [secrets.randbits(128) for _ in self.agents]
        version = hashlib.sha256(Path(__file__).with_name('agents.py').read_bytes()).hexdigest()
        self.participants = [{'label': profile['name'], 'kind': 'human', 'profile_id': profile['id']}]
        for i, (kind, agent) in enumerate(zip(kinds, self.agents[1:]), 1):
            agent.reset(seeds[i])
            self.participants.append({'label': BOT_INFO[kind][0] + f' · {i}', 'kind': kind,
                                      'version': version, **agent_data(agent)})
        self.archive = {'record_version': 'perudo-record-1', 'rules_version': RULES_VERSION,
                        'players': len(self.agents), 'starter': self.game.current_player,
                        'game_seed': game_seed, 'agent_seeds': seeds,
                        'agents': self.participants, 'moves': []}


class App:
    def __init__(self, database, workers=2):
        self.store = Store(database)
        self.lock = threading.RLock()
        self.games = {}
        self.current = {}
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix='perudo-bot')
        self.futures = []

    def close(self):
        self.pool.shutdown(wait=True)
        self.store.db.close()

    def create(self, profile_id, kinds, *, seed=None, starter=None):
        if not isinstance(kinds, list) or not 1 <= len(kinds) <= 4 or any(not isinstance(k, str) or k not in FACTORIES for k in kinds):
            raise AppError('Choose between one and four available bots.')
        with self.lock:
            old = self.games.get(self.current.get(profile_id))
            if old and old.phase not in ('completed', 'abandoned'):
                raise AppError('Finish or abandon your current game first.', 409)
            live = LiveGame(self.store.profile(profile_id), kinds, seed, starter)
            self.store.start(live.id, profile_id, live.participants)
            self.games[live.id] = live
            self.current[profile_id] = live.id
        self.kick(live)
        return live.id

    def owned(self, profile_id, game_id):
        with self.lock:
            live = self.games.get(game_id)
        if live is None or live.profile_id != profile_id:
            raise AppError('This game is not available for the selected profile.', 404)
        return live

    def view(self, profile_id, game_id):
        live = self.owned(profile_id, game_id)
        with live.lock:
            obs = live.game.observe(0)
            phase = live.phase
            reveal = event_data(live.reveal) if live.reveal else None
            # New-round hands never enter a reveal-screen response.
            if phase == 'reveal':
                dice = live.reveal.revealed_dice[0]
                history = []
            else:
                dice, history = obs.own_dice, [asdict(e) for e in obs.history]
            legal = [action_data(a) for a in obs.legal_actions] if phase == 'playing' and not live.thinking else []
            return {'id': live.id, 'revision': live.revision, 'phase': phase,
                    'thinking': live.thinking, 'fast_forward': not obs.dice_counts[0] and not obs.terminal,
                    'players': [{'label': p['label'], 'kind': p['kind'], 'dice': obs.dice_counts[i]}
                                for i, p in enumerate(live.participants)],
                    'own_dice': dice, 'round': live.reveal.round_number if phase == 'reveal' else obs.round_number,
                    'current_player': obs.current_player if phase == 'playing' else None,
                    'current_bid': asdict(obs.current_bid) if obs.current_bid and phase == 'playing' else None,
                    'history': history, 'legal_actions': legal, 'reveal': reveal,
                    'winner': obs.winner if phase == 'completed' else None, 'error': live.error}

    def advance(self, live, seat, action):
        event = live.game.step(seat, action)
        live.archive['moves'].append({'player': seat, 'action': action_data(action), 'event': event_data(event)})
        for agent in live.agents[1:]:
            agent.on_event(event)
        if isinstance(event, RoundResult):
            live.reveal = event
            if event.challenger == 0:
                live.challenges += 1
                live.correct += not event.bid_true
            if live.game.terminal:
                live.archive['result'] = {'winner': live.game.winner, 'actions': len(live.archive['moves']),
                                          'rounds': event.round_number, 'final_counts': list(live.game.observe(0).dice_counts)}
                live.phase = 'completed'
                self.store.finish(live, 'completed')
            elif live.game.observe(0).dice_counts[0]:
                live.phase = 'reveal'
        live.revision += 1

    def mutate(self, profile_id, game_id, revision, command, action=None):
        live = self.owned(profile_id, game_id)
        with live.lock:
            if type(revision) is not int or revision != live.revision:
                raise AppError('The game moved on. Your view has been refreshed; try again.', 409)
            if command == 'abandon':
                if live.phase in ('completed', 'abandoned'):
                    raise AppError('This game has already ended.', 409)
                live.phase = 'abandoned'
                self.store.finish(live, 'abandoned', 'player_left')
                live.revision += 1
            elif command == 'continue':
                if live.phase != 'reveal':
                    raise AppError('There is no round reveal to continue.', 409)
                live.phase, live.reveal = 'playing', None
                live.revision += 1
            elif command == 'action':
                if live.phase != 'playing' or live.game.current_player != 0 or live.thinking:
                    raise AppError('It is not your turn.', 409)
                if not isinstance(action, dict):
                    raise AppError('Choose a bid or challenge.')
                if action.get('type') == 'Bid':
                    move = Bid(action.get('quantity'), action.get('face'))
                elif action == {'type': 'Challenge'}:
                    move = Challenge()
                else:
                    raise AppError('Choose a bid or challenge.')
                self.advance(live, 0, move)
            else:
                raise AppError('Unknown game command.')
        self.kick(live)
        return self.view(profile_id, game_id)

    def kick(self, live):
        with live.lock:
            if live.phase != 'playing' or live.game.current_player in (0, None) or live.thinking:
                return
            live.thinking = True
            self.futures.append(self.pool.submit(self.bot_loop, live))

    def bot_loop(self, live):
        try:
            while True:
                with live.lock:
                    if live.phase != 'playing' or live.game.current_player in (0, None):
                        live.thinking = False
                        return
                    seat, revision = live.game.current_player, live.revision
                    obs = live.game.observe(seat)
                action = live.agents[seat].choose_action(obs)
                with live.lock:
                    if live.revision != revision or live.phase != 'playing':
                        live.thinking = False
                        return
                    self.advance(live, seat, action)
        except Exception:
            import logging
            logging.exception('Bot game failed')
            with live.lock:
                live.error = 'A bot encountered an error. This game was stopped and will not count as a completed game.'
                live.phase, live.thinking = 'abandoned', False
                live.revision += 1
                self.store.finish(live, 'abandoned', 'bot_error')


class Server(ThreadingHTTPServer):
    daemon_threads = True


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, status, value, mime='application/json; charset=utf-8'):
        raw = json.dumps(value).encode() if mime.startswith('application/json') else value
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'")
        if getattr(self, 'new_cookie', None):
            self.send_header('Set-Cookie', f'perudo_session={self.new_cookie}; HttpOnly; SameSite=Strict; Path=/')
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self.dispatch(False)

    def do_POST(self):
        self.dispatch(True)

    def dispatch(self, post):
        try:
            self.new_cookie = None
            host = self.headers.get('Host', '')
            allowed = {f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}'}
            if host not in allowed:
                raise AppError('Only local requests are accepted.', 403)
            if post and self.headers.get('Origin') not in (None, f'http://{host}'):
                raise AppError('Cross-site requests are not accepted.', 403)
            cookie = SimpleCookie(self.headers.get('Cookie', ''))
            token = cookie['perudo_session'].value if 'perudo_session' in cookie else None
            with self.server.session_lock:
                if token not in self.server.sessions:
                    token = secrets.token_urlsafe(32)
                    self.server.sessions[token] = {'csrf': secrets.token_urlsafe(32), 'profile': None}
                    self.new_cookie = token
                session = self.server.sessions[token]
            path = urlsplit(self.path).path
            if not post and path in ('/', '/app.js', '/style.css'):
                filename = 'index.html' if path == '/' else path[1:]
                mime = {'index.html': 'text/html', 'app.js': 'text/javascript', 'style.css': 'text/css'}[filename]
                return self.send(200, (STATIC / filename).read_bytes(), mime + '; charset=utf-8')
            app = self.server.app
            if post:
                if self.headers.get('X-CSRF-Token') != session['csrf']:
                    raise AppError('Refresh this page before continuing.', 403)
                if self.headers.get_content_type() != 'application/json':
                    raise AppError('Expected JSON.', 415)
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 16384:
                    raise AppError('Invalid request size.', 413)
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise AppError('Expected a JSON object.')
            if path == '/api/bootstrap' and not post:
                return self.send(200, {'csrf': session['csrf'], 'profiles': app.store.profiles(),
                                      'profile': app.store.profile(session['profile']) if session['profile'] else None,
                                      'game_id': app.current.get(session['profile']),
                                      'bots': [{'id': k, 'name': v[0], 'description': v[1]} for k, v in BOT_INFO.items()]})
            if path == '/api/profiles' and post:
                return self.send(201, app.store.save_profile(data.get('name')))
            if path == '/api/select' and post:
                profile = app.store.profile(data.get('id'))
                session['profile'] = profile['id']
                return self.send(200, {'profile': profile, 'game_id': app.current.get(profile['id'])})
            profile = session['profile']
            if not profile:
                raise AppError('Choose a profile first.', 401)
            if path == '/api/profile' and post:
                return self.send(200, app.store.save_profile(data.get('name'), profile))
            if path == '/api/stats' and not post:
                return self.send(200, app.store.stats(profile))
            if path == '/api/games' and post:
                return self.send(201, {'id': app.create(profile, data.get('bots'))})
            parts = path.strip('/').split('/')
            if len(parts) == 3 and parts[:2] == ['api', 'games'] and not post:
                return self.send(200, app.view(profile, parts[2]))
            if len(parts) == 4 and parts[:2] == ['api', 'games'] and post:
                return self.send(200, app.mutate(profile, parts[2], data.get('revision'), parts[3], data.get('action')))
            raise AppError('Not found.', 404)
        except AppError as error:
            self.send(error.status, {'error': str(error)})
        except (ValueError, TypeError, KeyError):
            self.send(400, {'error': 'Invalid request. Check your input and try again.'})
        except Exception:
            import logging
            logging.exception('Request failed')
            self.send(500, {'error': 'The local service encountered an error. Please try again.'})


def make_server(app, port=0):
    server = Server(('127.0.0.1', port), Handler)
    server.app = app
    server.sessions = {}
    server.session_lock = threading.RLock()
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--data-dir', type=Path, default=DEFAULT_DATA)
    args = parser.parse_args()
    args.data_dir.mkdir(parents=True, exist_ok=True)
    # A process lock protects the same database from two app instances, even
    # on different ports. The OS releases it after a crash.
    guard = (args.data_dir / 'app.lock').open('a+b')
    guard.seek(0)
    guard.write(b'0')
    guard.flush()
    guard.seek(0)
    try:
        if __import__('os').name == 'nt':
            import msvcrt
            msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        parser.exit(1, 'This data folder is already open in another Perudo server.\n')
    server = make_server(None, args.port)
    app = App(args.data_dir / 'perudo.sqlite3')
    server.app = app
    print(f'Perudo is ready: http://127.0.0.1:{server.server_port}', flush=True)
    print(f'Profiles and results: {args.data_dir.resolve()}\nStop with Ctrl+C.', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        app.close()
        guard.close()


if __name__ == '__main__':
    main()
