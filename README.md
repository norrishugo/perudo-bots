# Perudo Bots

## Play in your browser

The local human-versus-bots app is ready. On Windows, run
`& '.\Start Perudo.ps1'` in PowerShell from this folder, then open
[Perudo Club](http://127.0.0.1:8765). With Python on PATH, use
`python -m perudo.webapp` on any supported desktop platform.

Profiles and results are saved in `local_data/perudo.sqlite3`. No external
packages or online account are required. See [BROWSER_APP_GUIDE.md](BROWSER_APP_GUIDE.md)
for requirements, game flow, storage and restart behaviour.

A small Python engine for complete games of the agreed five-dice Perudo variant.
Supports 2–5 players, wild ones, elimination and private player observations.
The engine has no third-party runtime dependencies. Python 3.10+ is required.

Basic agents are now available: uniform random, binomial probability using the
player's own dice, Bayesian inference from opponents' calls, conservative,
aggressive and randomized-bluff variants. Saved move-by-move games support
verified replay. See
[AGENTS_GUIDE.md](AGENTS_GUIDE.md) for their assumptions, API, and initial results.

```powershell
python -m perudo.runner --games 90
```

The persistent league adds frozen policy checkpoints, separate tuning/evaluation
configurations, balanced 2–5 player schedules, per-table reports and regression
checks. See [LEAGUE_GUIDE.md](LEAGUE_GUIDE.md) for commands and interpretation.

## Run

From this folder with Python available:

```powershell
python -m unittest discover -s tests -v
python -m benchmarks.engine --games 1000 --output benchmarks/baseline.json
```

On the current machine, Python is bundled with Codex but is not on the shell's
PATH. The tests were run with that bundled Python 3.12.14 executable. To run
them here without changing system settings, use:

```powershell
$perudoPython = 'C:\Program Files\WindowsApps\OpenAI.CodexPrimaryRuntime.v26-1118-904-0_26.1118.904.0_x64__3k8sg7r9htsxt\dependencies\python\python.exe'
& $perudoPython -m unittest discover -s tests -v
& $perudoPython -m benchmarks.engine --games 1000
```

That bundled path may change when Codex updates. A normal Python installation
can run the project directly; installation of the package is optional.

## Use the engine

```python
from perudo import Game, Bid, Challenge, RoundResult

game = Game(players=3, seed=42)  # Random starter; five dice per player.
player = game.current_player
view = game.observe(player)
assert Bid(1, 1) in view.legal_actions
bid_event = game.step(player, Bid(1, 1))
result = game.step(game.current_player, Challenge())
assert isinstance(result, RoundResult)
print(result.loser, result.revealed_dice)
next_view = game.observe(game.current_player)
assert next_view.history == ()
```

- `Game.observe(seat)` returns a frozen snapshot. `own_dice` is private to that
  seat; counts, active seats, bids and current-round history are public.
- `view.legal_actions` is an immutable tuple of `Bid` and `Challenge` objects.
  It is empty for non-acting seats and after the game ends.
- `Game.step(seat, action)` validates and applies one move. Invalid actions
  raise `IllegalAction`; malformed values raise `ValueError`. Invalid moves
  never silently become another move or forfeit a die.
- A bid produces a `BidEvent`. A challenge produces a `RoundResult` revealing
  the old dice, loser, elimination, next starter and any final winner.
- Deliver public events to **all** agents. After a challenge the engine has
  already rerolled for the next round, and no previous-round history or reveal
  appears in new observations. Agents may retain events in their own memory.
- `Game.terminal` and `Game.winner` describe completion. Seat identifiers stay
  fixed when players are eliminated. The winning seat may be `0`, so test
  `winner is not None`, not its truthiness.

Only the trusted runner owns `Game`. Give agents observations and events, not
the game object, its seed, custom roller or private attributes. These Python
interfaces prevent accidental information leakage; they do not isolate hostile
code running in the same process. Process isolation for external bots is future
work, as are UI/network privacy controls.

## Rules: `perudo-1.0`

- Two to five seats, each starting with five independent fair six-sided dice.
- Random first starter; ascending cyclic seat order, skipping eliminated seats.
  An explicit `starter=` is available for balanced evaluation and tests.
- Opening bids may use any face, including ones, with positive quantity at most
  the total remaining dice. That cap applies to every bid.
- For non-one bids, increase quantity with any non-one face, or increase the
  face at the same quantity. For ones-to-ones, strictly increase quantity.
- Switching from quantity q on a non-one face to ones requires at least
  ceil(q/2); switching from q ones to a non-one face requires at least 2q+1.
- Ones match all non-one bids. Ones bids count only ones. This remains true
  when a player has a single die; there is no palifico.
- The acting player can challenge the immediately preceding bid. There is no
  challenge before the opening bid. A bid means **at least** its quantity.
  Equality makes it true. A true bid costs the challenger one die; a false bid
  costs the bidder one die.
- The loser starts the next round if still active; otherwise the next surviving
  seat starts. All surviving dice are rerolled. At zero dice a player is out;
  the last survivor wins. No calza, dice recovery or other special rules.

Examples: five fours → three ones is legal, but two ones is not. Six fours →
three ones is legal. Three ones → seven twos is legal if at least seven dice
remain; six sixes is not. Ten ones with ten dice remaining leaves only a
challenge. If a bid of four twos matches two twos and two ones, it is true.

## Testing and reproducibility

Tests cover bid transitions exhaustively against an independent ordering,
challenge equality, wild ones, elimination, turn wraparound, terminal states,
invalid moves, hidden information and history reset. Generated games cover all
four player counts with 100 seeds each and identical seeded replays.

The optional trusted `roller(counts, round_number)` callback returns one hand
per seat, including empty tuples for eliminated seats. It supports prescribed
rolls and recorded-roll replay; returned hands are validated before use.
Completed-game archives use the `perudo-record-1` schema (see AGENTS_GUIDE.md);
there is no live-state save/resume API. For same-version seeded replay, retain
player count, seed, explicit starter if supplied, and ordered `(seat, action)`
pairs. For archival replay across Python/engine changes, retain actual rolls
through the trusted runner. Never provide these privileged records to agents
before reveals. Policy randomness must use a separate random generator.

## Performance baseline

See `benchmarks/baseline.json` for the measured machine, Python version, seed,
workload and raw timings. The harness samples legal actions uniformly only to
exercise the engine; it is not the Phase 2 strategic-agent implementation.

Two timings are reported: complete random simulations (including in-memory
trace recording), and engine replay (excluding action selection but including
initialization and loop overhead). Measurements exclude UI, networking,
observation construction and learning. They are a local baseline, not a promised
training throughput or a statistically controlled comparison across machines.

A 100-games-per-format profile identified turn transitions, dice generation
and first-time legal-menu construction as the main engine costs. Legal menus
are cached using public bidding state only. No compiled backend is needed to
proceed to baseline agents; a numeric performance target remains open.

See `PROJECT_PLAN.md` for the decisions, completed work and next phases.
