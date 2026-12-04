# Perudo browser app

The first playable app is local: one human versus 1–4 bots, with saved usernames,
results and statistics. It uses the existing engine and all six non-ML agents.

## Requirements and launch

- Windows, macOS or Linux with **Python 3.10 or newer**, including its standard
  SQLite module. The Windows launcher can also find Codex's bundled Python.
- A current browser with JavaScript and cookies enabled. Edge and Chrome are
  suitable; the app was checked in the Codex browser on this machine.
- One available local port (default **8765**) and write access to the data folder.
- No pip packages, Node.js build, internet connection, cloud account or hosting
  subscription is needed. No external fonts, analytics or assets are loaded.

On Windows, open PowerShell in this project folder and run:

```powershell
& '.\Start Perudo.ps1'
```

The launcher uses Codex's bundled Python when available, then looks on PATH. Keep
the terminal running and open **http://127.0.0.1:8765** in your browser. Stop
the server with Ctrl+C. If local script execution is restricted on your machine,
use the Python command directly rather than changing your system policy:

```powershell
python -m perudo.webapp
```

If Python is not on PATH, call its full executable path followed by
`-m perudo.webapp`; README.md identifies the bundled Python used in testing.

Alternative port or data folder:

```powershell
python -m perudo.webapp --port 8766 --data-dir C:\Path\To\PerudoData
```

Use the address printed by the server. The app only listens on this computer;
other devices cannot connect. A process lock prevents opening the same database
with two servers, including on different ports. Close the existing server before
restarting it. There is no installation or background startup task.

## Playing

1. Create or select a local username. Names are unique on this computer, with
   case-insensitive matching; renaming a profile preserves its identity/stats.
2. Choose **Create a lobby**. Select 1–4 bots; duplicate types are allowed.
3. **Start game** begins a complete five-dice game with a random first player.
4. On your turn, choose a quantity and face, then **Bid**, or **Challenge** the
   current call. The controls offer only legal moves. Ones are wild throughout.
5. After a challenge, inspect all revealed dice and who lost a die; choose
   **Next round** to continue. The next hand stays hidden during the reveal.
6. If you lose your final die, remaining bots automatically fast-forward. The
   final result still shows the winner and final challenge, and is saved.
7. **Play again** returns to the lobby with the same opponents. **Statistics**
   shows your local record. **Abandon game** asks for confirmation and records
   an abandoned game separately, without inventing a winner.

Closing or refreshing the browser does not abandon a game. Select the same
profile while the service is still running to reconnect. Bots may finish their
current turn, but the game waits for the human or the next-round acknowledgement.

The first version does **not** restore unfinished games after the Python service
is stopped or crashes. On the next start, those games are recorded as abandoned
with the distinct reason `service_restart`. Completed games and profiles remain.
After an unexpected service restart, refresh the browser to establish a new session.

## Storage and statistics

Default location, relative to this project:

```text
local_data/perudo.sqlite3
local_data/app.lock
```

The data folder is excluded by `.gitignore`. To back up your profiles and results,
stop the service and copy `perudo.sqlite3`. The lock file is not your game data.
Browser checking used a **separate** database under `local_data/preview/`, with
the test username “Preview Player”; the default database is not seeded with test
results.

Saved records include stable human identity, rules version, bot source version
and parameters, seat order, game status, challenge outcomes, and the internal
move/reveal archive. Completed archives use the existing `perudo-record-1`
structure. The UI provides aggregate and recent-game views; an archive-export
button is not part of v1.

Human statistics include completed games, wins, win rate, challenge success with
counts, abandoned/interrupted games, and breakdowns by table size and opponent
lineup. Human lineup summaries pool bot versions; the bot table separates source
versions. Each bot seat also has a recorded outcome, including multiple seats of
the same type. Repeated refreshes or requests do not count a result twice.
Abandoned-game challenges are not included in completed-game challenge accuracy.

Casual human/AI results are separate from `league/` benchmark data and are not a
confirmatory human study. A local username is not authenticated identity: anyone
using this computer can select it. Passwords, online accounts and synchronization
are deferred as agreed.

## Tools and architecture

| Component | Implementation | Requirement |
|---|---|---|
| Rules and bots | Existing Python engine and agents | Python 3.10+ |
| Local service | Standard-library threaded HTTP server, JSON endpoints | Local port only |
| Bot turns | Background executor; per-game synchronization | CPU; no GPU |
| Persistence | Standard-library SQLite | Writable local data folder |
| Interface | HTML, CSS and plain JavaScript | Browser; no build pipeline |
| Updates | Short polling while a game is active | Local connection to the service |

The local service owns full game state. Browser responses include only the
human hand and public information; bot hands are disclosed only in challenge
reveals. Session cookies select the local profile, requests carry a session
anti-forgery token, and actions include a revision to reject stale/double moves.
Slow bot inference runs outside the request path. Statistics are committed once
on game completion rather than by the browser.

The server is intentionally a local prototype, not a production internet server.
Online mode will need authenticated identities, joining/invites, a production
web server and transport protection, disconnect policies and durable live-game
recovery. Game rules and player-specific observations can be reused. Bot APIs,
engine code and frozen league checkpoints were not changed for this app.

## Validation

**54 automated tests pass**, covering the original engine/agents/league plus
profiles, SQL persistence, name conflicts, private observations, stale/illegal
moves, reveal separation, human wins, elimination/fast-forward, result counting,
replay-compatible archives, abandonment/restart handling and HTTP/session checks.

Browser checks exercised profile creation, lobby bot selection, legal actions,
challenge/reveal, refresh recovery, a full game with automatic fast-forward,
saved results and separate abandonment counts. Layouts were inspected at desktop
and phone widths. No large league evaluation was rerun: the engine and policies
are unchanged.

![The browser game table](docs/browser-game.jpg)
