# Perudo Bots — Project Plan

Status: Phases 0–3 implemented and tested; 3,960-game frozen evaluation completed. Phase 5 browser app comes next, before Phase 4 ML experiments. App principles are being specified; implementation has not started. No agent promotion has been established.
Created: 19 November 2026. Last updated: 21 November 2026.

This is the editable source of truth for project scope, decisions and progress. Update checkboxes as work is completed, and record material decisions in the log below. **Agreed** means explicitly selected by the user; **proposed** means a recommendation awaiting a decision; **open** means unresolved. An assistant suggestion in the earlier discussion is not automatically an agreement.

Source: [Perudo AI Research Review](chatgpt-conversation://6aff6326-4a50-83eb-bef3-56fbb984b301) and the project-plan request of 19 November 2026. This document preserves planning context; it does not independently verify the earlier literature review or its reported results.

## 1. Goals and scope

Build a strong Perudo bot while learning and comparing AI and machine-learning techniques. The ambition is to beat the user and experienced human opponents consistently; this is an experimental goal, not a guaranteed result or a claim of universal superiority.

Deliver:

1. A correct, efficient environment that simulates complete multiplayer games.
2. Understandable non-ML agents that establish meaningful baselines.
3. A reproducible league and evaluation procedure for measuring playing strength.
4. Experiments with several learning and opponent-modelling methods, documenting what each teaches.
5. A simple app supporting multiple human and AI players through the same engine.

**Agreed priority (updated 21 November 2026):** engine → basic non-ML agents → league/evaluation → browser human/AI app (Phase 5) → ML experiments (Phase 4). Preserve the original phase numbers for reference; implement Phase 5 before Phase 4.

For the first version, exclude special-rule variants, elaborate UI, and premature performance rewrites. Smaller games may be separate learning experiments; they do not replace the five-dice target benchmark.

## 2. Rules specification

### Confirmed rules

| Item | Agreement |
|---|---|
| Starting dice | Each player initially has five dice. |
| Wild ones | Ones count toward bids on faces 2–6. A bid on ones counts only ones. |
| Non-one → ones | From quantity q, the minimum ones quantity is ceil(q/2). |
| Ones → non-one | From q ones, the minimum quantity on a non-one face is 2q + 1. |
| Special rules | No calza, palifico, exact-count call, dice recovery, or other special rules. Wild ones remain active when a player has one die. |

Examples for transition tests: five fours → at least three ones; six fours → at least three ones; three ones → at least seven of a non-one face. These transitions specify minimum quantities, not a requirement to bid exactly that quantity.

### Confirmed standard mechanics

Confirmed by the user on 19 November 2026 when engine implementation began:

- Use independent, fair six-sided dice; reroll all surviving dice at the start of each round.
- A bid (quantity, face) claims **at least** that many matching dice across all active players.
- Between non-one faces, increase quantity (allowing a lower face), or increase face at the same quantity. Between ones bids, strictly increase quantity.
- On their turn, a player either raises legally or challenges the immediately preceding bid; no challenge before an opening bid.
- If matching dice are at least the bid quantity, the challenger loses one die; otherwise the bidder loses one die. Equality therefore makes the bid true.
- Eliminate a player at zero dice; the final surviving player wins the game.
- The player who loses a die starts the next round if still active.
- Each player sees their own dice and public game information; all dice are revealed to resolve a challenge.

### Rule decisions resolved for engine version perudo-1.0

| ID  | Question                                                                                                                                                                                                                                           | Needed by          |
| --- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------ |
| R01 | Support 2–5 players. League v1 weights player counts equally, then tables equally within each count. | Implemented |
| R02 | Random first starter; ascending cyclic seat order 0 → 1 → 2 → …, confirmed in chat. | Resolved |
| R03 | If the round loser is eliminated, who starts next: the next surviving player in turn order, or another rule? A: The next player by turn order starts next.                                                                                         | Phase 0            |
| R04 | Can an opening bid be on ones? What opening quantities are legal? A: any valid bid can be an opening bid, including ones.                                                                                                                          | Phase 0            |
| R05 | May bids exceed the total dice remaining? If yes, how is an unbounded bid space represented for agents and learning? No silent cap. A: bids cannot exceed the total dice number.                                                                   | Phase 0            |
| R06 | Standard mechanics above confirmed in chat, including fair rerolls, at-least bids, equality, die loss and elimination. | Resolved |
| R07 | Confirm what reveal information and previous-round history remain available to players and agents. A: Part of the engine should be a history of calls for the current round. Previous round history should be hidden and up to the agent to track. | Observation design |

A rules decision changes legal play and must be versioned. Any temporary assumption used in a prototype must be labelled in configuration and results; it must not silently become the benchmark ruleset.

## 3. Architecture

The engine uses these boundaries. Engine state, observations, actions, events, baseline agents and league evaluation are implemented; learning adapters and the app remain future work.

| Component | Responsibility |
|---|---|
| Rules and engine | Validate actions, advance turns, roll dice, resolve challenges, remove dice, eliminate players and finish games. No UI or training dependency. |
| Full state | Engine-owned private dice, public counts, active seats, turn, current bid, round state and terminal result. |
| Player observation | Own dice, public counts and seats, current bid, acting player and permitted history. Never expose opponents' unrevealed dice or future random draws. |
| Action interface | Explicit Bid(quantity, face) and Challenge actions, with one authoritative legality implementation. Finite enumeration/action masks depend on R05. |
| Agent interface | Choose an action from a player observation and legal-action description. Permit agent-local memory and separately seeded randomness. |
| Simulation runner | Run complete games, handle agent failures, collect events and support batch execution without UI or networking overhead. |
| Evaluation and league | Schedule mixed tables, freeze opponents/checkpoints, rotate seats, compute metrics and save reproducible reports. |
| Learning adapters | Translate observations, actions and rewards into the selected learning framework without duplicating game rules. |
| Human/AI app | Present player-specific views and submit actions to an authoritative engine. Human and AI seats use the same rule checks. |

Proposed interface responsibilities: initialize a game; return a player's observation; describe legal actions; apply an action; emit public/reveal events; report a terminal result. Implemented API details are in README.md. Game state is mutable and trusted; player observations and events are immutable. Current-round history is a tuple of bid events. Completed-game serialization is implemented as perudo-record-1; live-state save/resume remains open.

### Correctness and efficiency principles

- Keep hidden information private at the API boundary, not merely hidden visually in the app.
- Inject controllable randomness. Record engine and agent seeds separately, along with rules version, agent versions and configuration.
- Support prescribed rolls for tests and replay. Privileged debug logs must be separated from agent-visible events.
- Start with a clear reference implementation. Profile before choosing compiled code, batching or other optimizations; require behavioral equivalence after optimization.
- Measure both engine-only transitions/second and complete games/second, with player count, hardware, policy and logging settings recorded. Set throughput targets after an initial measured baseline.
- Do not assume identical sequential seeds produce comparable dice after policies diverge. Define a deliberate roll-stream coupling scheme if using matched randomness in evaluations.

### Design choices and remaining open items

| ID  | Decision                                                     | Current position                                                                                                                                                           |
| --- | ------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| A01 | Implementation language and build-versus-adapt | Implemented as an original Python 3.10+ reference engine, with no third-party runtime dependencies or reused engine code. Implementation choice under the request to proceed. |
| A02 | State layout, action encoding, history and replay format | Mutable trusted Game; frozen observations/events; explicit Bid/Challenge objects; current-round history only. Completed-game perudo-record-1 archives support prescribed-roll replay; live-state save/resume remains open. |
| A03 | Invalid actions, exceptions and timeouts | Engine rejects invalid actions without changing state. Competition forfeits/timeouts remain open for the runner. |
| A04 | Performance target and optimization stack                    | Measure first; no numerical target or compiled backend selected.                                                                                                           |
| A05 | Dependency management, test framework and experiment storage | Standard-library unittest and pyproject.toml; JSON benchmarks, completed-game archives and persistent league run directories with locked suites, source snapshots and per-game JSONL. |
| A06 | App platform and multiplayer mode | Confirmed 21 November: browser UI, one local human versus bots, persistent local profiles without passwords; multiple humans and online accounts later. See Phase 5 for proposed architecture and remaining UI decisions. |
| A07 | Compute/time budget and first ML method                      | Decide after baseline strength and simulation cost are measured.                                                                                                           |

## 4. Evaluation and learning objectives

**Agreed direction:** a league of different strategies, with full-game wins and smaller subgoals used to study progress. The exact benchmark and training reward remain proposed.

Proposed primary metric: full-game win rate, broken down by player count, table composition and seat, with uncertainty intervals and game counts. Do not pool different formats into a single unexplained score. Under symmetric conditions, 1/N is the equal-strength reference for an N-player table.

Secondary diagnostics: own dice lost per active round, challenge accuracy, successful bluff frequency under a stated definition, opponent attrition, game length, decision time and performance from selected dice configurations. These describe behavior; none alone establishes strength.

A round usually has one loser and several survivors, rather than one winner. Avoiding immediate die loss is a useful subgoal, but maximizing round survival is not established to maximize eventual victory. Which opponent loses dice and who acts next can matter. Do not encode “losing a die can never be strategically beneficial” as an engine invariant or proven theorem.

Proposed evaluation protocol:

- Maintain a frozen evaluation suite distinct from training opponents and tuning games.
- Include random, conservative, aggressive, probability-based and randomized-bluff policies, plus historical checkpoints.
- Evaluate both head-to-head games and mixed multiplayer tables; pairwise results alone do not characterize multiplayer strength.
- Rotate seats and starting positions, use recorded fresh evaluation seeds, and report matchup-specific failures alongside averages.
- Preselect sample sizes or a stopping rule and an improvement threshold; those values remain open. Account for dependence when using paired games or repeated human opponents.
- Retain checkpoints and report regressions. League rankings may be supplementary; matchup matrices remain necessary when strengths are non-transitive.
- Evaluate against adapting humans eventually, with repeat sessions and disclosed sample sizes. Define the human-success criterion before claiming the project goal has been reached.

Proposed first RL reward: +1 for winning the complete game, 0 otherwise. Compare dice-retention or other shaping only as controlled experiments; measure whether shaping improves full-game performance. Reward weights and the treatment of elimination before game end are unresolved.

## 5. Phased roadmap and completion gates

### Phase 0 — Freeze rules and interfaces

- [x] Resolve R01–R07 and record each answer in the decision log.
- [x] Select the implementation approach and inspect any candidate code before reuse.
- [x] Specify state, observations, actions, randomness and agent boundaries.
- [x] Write worked bidding and challenge examples, including edge cases.

**Exit gate:** an unambiguous, versioned rules specification and agreed implementation approach. Unresolved rules must not be hidden in code defaults.

### Phase 1 — Correct, efficient engine (first implementation priority)

- [x] Implement complete games: setup, rolls, bidding, challenge, die loss, elimination and next-round transitions.
- [x] Verify odd/even half-round-up transitions, double-plus-one transitions, ones-only counts, wild counts and every raise category.
- [x] Test equality on challenge, opening turns, elimination/starter behavior, final winner and invalid actions.
- [x] Test invariants: nonnegative dice counts, correct active player, exactly one die lost per resolved challenge under the confirmed rules, and no actions after termination.
- [x] Verify observations cannot expose hidden dice, internal random state or privileged logs.
- [x] Run reproducible generated legal games and compare optimized behavior with the reference if optimization is introduced.
- [x] Benchmark, profile and document initial throughput; optimize measured bottlenecks only.

**Exit gate:** agreed rules covered by passing tests, reproducible full games without observed invariant violations, verified observation privacy, and a recorded performance baseline. No ML or full app required.

### Phase 2 — Basic non-ML agents

- [x] Implement a uniform random legal agent for smoke testing and a weak reference.
- [x] Implement a binomial probability agent incorporating its own dice.
- [x] Implement a simple Bayesian agent that infers opponents' hands from current-round calls (brought forward at the user's request).
- [x] Use a small runner to compare behavior, check legality and save reproducible aggregate results.
- [x] Optional follow-up requested and completed: conservative/aggressive and randomized-bluff variants, plus persisted per-move game records and validated replay.

Probability baseline: for a bid (q, f), let k be the matches in the agent's own dice and n the number of unseen dice. Under independent fair dice without conditioning on opponents' bids, compute P(k + X >= q), with X binomial(n, 1/3) for non-one faces and binomial(n, 1/6) for ones. This probability is exact under that model; the resulting action policy is a heuristic, not optimal play, and ignores information conveyed by bidding behavior.

**Exit gate:** legal, reproducible baseline agents with documented choices and preliminary matchup results. Require valid comparisons, not a presumption that every new policy wins every matchup.

### Phase 3 — League and evaluation

- [x] Implement scheduling across seats, player counts and mixed opponent compositions.
- [x] Separate training, tuning and frozen evaluation configurations.
- [x] Save agent versions, seeds, rules, metrics and uncertainty estimates.
- [x] Add historical checkpoints and regression reports.
- [x] Select and document v1 benchmark sizes and promotion defaults; define a prospective human-success criterion. Human recruitment and clustered analysis remain future study work.

**Exit gate:** one repeatable benchmark report can compare two agents fairly and expose weaknesses by opponent/table type.

### Phase 4 — ML and strategic experiments (after Phase 5)

Candidate progression, with exact order and algorithms still open:

| Experiment | Learning purpose | Evaluation question |
|---|---|---|
| Bayesian opponent modelling | Infer hidden dice and policy tendencies from observed actions; start with explicit non-neural models. | Does using bidding history improve on dice-only probabilities? |
| Tabular regret minimization on a small two-player variant | Learn mixed strategies and game-theoretic evaluation. | Can small-game results be reproduced and weaknesses measured? Do not transfer equilibrium claims to full multiplayer play. |
| DQN or PPO baseline | Learn action/value representations and legal-action handling. | Does learning outperform the frozen baseline suite at a stated compute budget? |
| Population or league self-play | Study opponent diversity and training instability. | Does diversity improve held-out performance and reduce historical regressions? |
| Search and adaptation | Combine inference, learned values and planning. | Is any performance gain worth the extra decision time, and does it survive unfamiliar opponents? |

- [ ] Select one first experiment and budget; document its hypothesis before training.
- [ ] Compare sparse rewards with shaping, and current-state observations with history where appropriate.
- [ ] Use multiple training seeds and preserve failed experiments as well as successes.
- [ ] Report learning curves, held-out strength, runtime and limitations.

**Exit gate for each experiment:** reproducible results and a clear conclusion, including negative results. Complex methods are optional extensions, not prerequisites for a usable bot.

### Phase 5 — Browser human/AI app (next, before Phase 4)

#### Confirmed product requirements — 21 November 2026

- Play in a browser, with a structure that can support online play later.
- First release: one human versus bots on this computer. Multiple human players and online joining come later.
- Humans create a username with a persistent local profile and saved playing statistics. No password or online account in the first release.
- A basic visual game screen shows the human's own dice, current-round calls, other players, turn information and controls for bidding/challenging.
- A menu lets the human create a lobby, select which bots occupy the other seats, and start play.
- Preserve the agreed rules: 2–5 total players, five starting dice each, wild ones and the existing bid/challenge/elimination rules.
- Starting a lobby launches a whole game, continuing until one player remains.
- If the human is eliminated, automatically fast-forward the remaining bot turns and display the final game results. This is a completed game, not an abandonment.
- Record abandoned games separately from completed games and wins; show their count separately.

#### Proposed implementation principles

These are recommendations, not additional user-confirmed requirements. Finalize the remaining user-facing choices before implementation.

1. **One authoritative engine.** A local Python service owns the existing Game and runs the bots. The browser displays the human's observation and submits actions. Keep rule validation and random rolls in the existing engine; do not reimplement the rules in the browser.
2. **Private data stays out of the browser.** Send only the human's dice and public information, not opponents' hidden hands or seeds. On a challenge, show the public reveal. This protects the future online design as well as the local experience.
3. **Separate display, game control and storage.** The browser, game service and profile/results store have distinct responsibilities. Reuse the existing agents and engine through a new interactive runner; the current batch runner completes games without waiting for human input and cannot serve directly as the UI controller.
4. **Durable local profiles.** Store a stable player ID, editable display username, results and versioned bot identities in a local database (SQLite proposed). A username is a profile label, not authenticated identity. Accounts and cross-device synchronization are deferred. Local stats survive browser restarts without relying on browser-only storage.
5. **A lobby starts a complete game (confirmed).** For v1: one human plus 1–4 selected bots, allowing duplicate bot types as separate seats. Offer the six existing agent types with short descriptions; use fixed documented defaults initially. Starting the lobby begins a full game, with rounds continuing until one player remains. After human elimination, automatically fast-forward the remaining bots and show the final results; do not offer a watch-or-skip choice.
6. **Clear round progression.** Display who called what, the current bid and whose turn it is. Offer quantity/face selection, a submit button and a separate challenge button. Disable illegal choices. After a challenge, pause on the reveal and explain who lost a die before continuing. Do not show the next private hand before the reveal is dismissed. The game service can retain the reveal event while delaying delivery of the next observation.
7. **Fair records and statistics.** Persist game identity, rules version, player/bot identities and versions, seat order and outcomes. Count a completed game's result once, even after repeated requests or refreshes. Show games played, wins, win rate, and challenge success with sample counts; break results down by player count and opponents. Keep human casual games separate from the frozen bot benchmark and any future confirmatory human study.
8. **Responsive browser flow.** Run slow bot decisions outside the web request/UI path, show a thinking indicator, and reject duplicate or stale actions using the expected turn/state version. Browser refresh should reconnect to the current in-memory game without another move or duplicate result. Crash/restart recovery of unfinished games is a separate open choice; profiles and completed results must persist regardless.
9. **Online-ready boundaries, local deployment first.** Keep lobby, player-session and game identifiers separate, with per-player observation access. Bind the initial service to this computer. Future online play adds authentication, joining/reconnection and hosting to these boundaries; it is not just exposing the local profile selector to the internet.

#### Proposed screen flow

Profile selection / create username → main menu (play, statistics) → lobby → game table → round reveal → next round → final result → rematch or lobby.

The table presents the human's dice clearly, other seats with names/type and remaining dice counts, a current bid/turn indicator, current-round call history and bid/challenge controls. Provide basic responsive sizing and keyboard-accessible controls; elaborate artwork is deferred.

#### Product choices and resolution status

| ID | Choice | Proposed default |
|---|---|---|
| UI01 | Start a full game or an isolated round from the lobby? | Confirmed 21 November: full game, beginning with five dice each and continuing until one player remains. |
| UI02 | What happens when the human is eliminated before bots finish? | Confirmed 21 November: automatically fast-forward the remaining bot turns, finish and record the full game, then display the results. |
| UI03 | How should deliberately abandoned games count? | Confirmed 21 November: record separately as abandoned, excluding them from completed-game win rate and displaying the count separately. Do not invent a game winner. |
| UI04 | Must unfinished games survive closing/restarting the local service? | Browser refresh/reconnect in v1; service-restart recovery deferred. Persist completed results and profiles. |
| UI05 | Display-name changes and duplicate names? | Stable internal IDs; names unique within this local profile store, with renaming preserving past stats. |
| UI06 | Frontend framework, API transport and local launch command? | Select during implementation after the product flow is agreed; no framework dependency is selected by this plan. |

The chosen v1 local profile / single-human scope is settled. The remaining proposals are recorded explicitly rather than being silently treated as agreed.

- [x] Choose the platform and initial mode: browser, one local human versus bots, local profiles without passwords.
- [ ] Support multiple human and AI seats, private dice views, public counts, bid history, challenge reveals and game results.
- [ ] Validate all actions through the existing engine and make legal actions understandable to humans.
- [ ] Handle chosen-mode requirements such as private handoff, disconnections or timeouts.
- [ ] Run end-to-end human/AI games and check information privacy from each seat.
- [ ] Collect repeat-session human evaluation using the protocol defined in Phase 3.

**Exit gate:** users can complete mixed human/AI games under the agreed rules, and results are suitable for measuring progress toward the human-playing goal.

## 6. Decision log

Keep stable IDs. Append new decisions with date, status, rationale and consequences; mark replaced decisions as superseded rather than deleting their history.

| ID | Date | Status | Decision and rationale |
|---|---|---|---|
| D001 | 2026-11-19 | Agreed | Five dice per player initially; focus on the user's chosen Perudo variant. |
| D002 | 2026-11-19 | Agreed | Wild ones; non-one → ones uses half rounded up, ones → non-one uses double plus one. |
| D003 | 2026-11-19 | Agreed | No calza, palifico or other special rules; keep the initial ruleset focused. |
| D004 | 2026-11-19 | Agreed | Implement the engine before basic non-ML agents, then league/evaluation, ML and the app. Correctness is the first dependency. |
| D005 | 2026-11-19 | Agreed direction | Compare a league of strategies and track game wins plus smaller subgoals. Exact metrics, rewards and promotion thresholds remain open. |
| D006 | 2026-11-19 | Implemented boundary | Separate trusted engine from immutable observations and public events; future agents, evaluation, learning and app reuse one rules implementation. |
| D007 | 2026-11-19 | Proposed | Use terminal win reward first; test reward shaping instead of assuming round survival is an equivalent objective. |
| D008 | 2026-11-19 | Superseded by D011 | Language/build decision was open at planning; implementation choice is now recorded below. |
| D009 | 2026-11-19 | Agreed | Support 2–5 players; random starter; any valid opening including ones; cap every bid at total dice; next surviving seat starts after elimination. User answers in the plan. |
| D010 | 2026-11-19 | Agreed | Standard mechanics and ascending cyclic seat order confirmed in chat. Expose only current-round bid history; agents retain earlier public events themselves. |
| D011 | 2026-11-19 | Implemented | Original Python engine with no external runtime dependencies, standard-library tests and a small benchmark harness. No external engine code reused. |
| D012 | 2026-11-19 | Implemented | Invalid actions raise errors without changing state. Challenge returns a public reveal event, then observations show fresh hands and empty history for the next round. |
| D013 | 2026-11-19 | Agreed | User selected random → naive binomial using own dice → simple Bayesian dice inference from calls as the first agent sequence. Bayesian inference moves forward from the later experiments; conservative/aggressive variants remain optional follow-up. |
| D014 | 2026-11-19 | Implemented | Both informed agents use a shared immediate-safety action heuristic. The Bayesian agent uses multinomial hand priors and a fixed softmax-plus-uniform action likelihood; no learned opponent parameters or historical hand persistence. Assumptions are documented in AGENTS_GUIDE.md. |
| D015 | 2026-11-19 | Implemented | Small seeded runner with separate agents and policy seeds, public-event broadcast, balanced cyclic seat rotations and JSON comparison reports. This is not yet a persistent league. |
| D016 | 2026-11-19 | Implemented at user request | Phase 2 optional follow-up: conservative and aggressive threshold policies, a configurable plausible-bluff mixture, and completed-game JSON archives with prescribed-roll replay. Defaults and limitations are documented in AGENTS_GUIDE.md. |
| D017 | 2026-11-19 | Implemented | Phase 3: locked split-specific suites, 2–5 player tables, every candidate-seat/start-seat pair per cycle, shuffled opponent seats and independent per-candidate seed streams. |
| D018 | 2026-11-19 | Implementation default | Fixed evaluation budget: 20 cycles, 1,980 games per candidate. Equal player-count then equal table weighting. Pointwise descriptive intervals; conservative simultaneous Hoeffding bounds for promotion. |
| D019 | 2026-11-19 | Implementation default | Promotion requires supported macro gain >2 percentage points and ruling out >5-point loss on every table at comparison-wide alpha 0.05. Inconclusive is an expected outcome; no automatic incumbent replacement. |
| D020 | 2026-11-19 | Implemented | Historical baselines-v1 source snapshot with hashes; immutable-by-workflow run directories, per-game metrics/seeds and incompatible-report rejection. |
| D021 | 2026-11-19 | Prospective study default | Human success means beating the equal-seat 1/n reference with simultaneous cluster-aware confidence in each 2–5 player format against a predeclared experienced cohort. Plan 200 games and at least 20 sessions per format, at least 10 humans overall; finalize recruitment/clustering before collection. Not a universal superiority claim. |
| D022 | 2026-11-21 | Agreed | User moved Phase 5 browser app before Phase 4 ML. Supersedes the last two stages of D004; retain phase numbers for continuity. |
| D023 | 2026-11-21 | Agreed | Browser interface, persistent named human profiles/stats, own-dice and call-history display, other-player display, human bid controls, and a lobby for selecting bots and starting play. |
| D024 | 2026-11-21 | Agreed | First playable version is one human versus bots on this computer, with local profiles and no passwords. Multiple humans and online accounts are deferred. |
| D025 | 2026-11-21 | Proposed | Local Python authority reusing the engine/agents, browser receiving only permitted observations, durable local storage, and explicit lobby/game/reveal/result screens. Remaining UI choices are listed in Phase 5. |
| D026 | 2026-11-21 | Agreed | Start launches a whole game. Human elimination automatically fast-forwards the remaining bots and displays final results. Abandoned games are recorded separately. Resolves UI01–UI03 and replaces the proposed watch-or-skip choice. |

New-entry template:

- ID / date:
- Status: proposed / agreed / rejected / superseded
- Question and chosen answer:
- Rationale and alternatives:
- Consequences for rules, code or evaluation:
- Supersedes / related open-question IDs:

## 7. Implementation status and immediate next step

The engine implements rules version `perudo-1.0`. See README.md for the exact API,
worked examples, how to run tests and benchmarks, and the boundary between
trusted engine state and player observations.

Completed validation:

- 14 passing tests, including exhaustive bidding menus against an independent ordering.
- 400 generated complete games (100 seeds for each of 2–5 players), each replayed identically.
- Tests for challenge equality, wild ones with one die, elimination, turn order,
  observation privacy, history reset, malformed rolls and invalid-action state preservation.
- Benchmark: 1,000 games for each player count plus engine-only action replay;
  raw measurements and hardware metadata are in benchmarks/baseline.json.
- Profile inspected on 100 games per format. No compiled backend or substantial
  optimization introduced; public legal-action menus are cached.

The requested first three non-ML agents and their shared runner are complete.
The full suite now has 30 passing tests, including independent checks of
binomial probabilities, Bayesian likelihoods and posterior updates, information
boundaries, event delivery and mixed-agent games for 2–5 players.

Initial comparisons (master seed 20261119, balanced cyclic seating): in 300
three-player games, random won 0, binomial won 34 and Bayesian won 266. In 200
head-to-head games, binomial won 22 and Bayesian won 178. Parameters were fixed
before evaluation. Raw results, approximate confidence intervals and settings
are in benchmarks/agents_mixed.json and benchmarks/agents_head_to_head.json.
These results concern only these table compositions, not general strength.

The optional follow-up is also complete: 39 tests pass; five representative
move-by-move games are saved in benchmarks/example_games/. A 200-game table
with probability, Bayesian, conservative, aggressive and bluff agents produced
23, 156, 16, 4 and 1 wins respectively. See benchmarks/agents_variants.json.
The new variants diversify behaviour but did not outperform the original
probability/Bayesian policies in this experiment. No post-result tuning was done.

Phase 3 is now complete: 47 tests pass, historical policies are frozen in
league/checkpoints/baselines-v1, and training/tuning/evaluation suites are locked
and separate. Full reports and 3,960 per-game results are saved in league/runs/.

The fixed 1,980-game-per-candidate evaluation gave weighted win rates of 35.2%
for binomial and 57.1% for Bayesian. The estimated gain is 21.8 percentage points,
with a conservative simultaneous interval of 15.1–28.5 points. Formal promotion
is inconclusive: a >5-point regression cannot be ruled out on every table. Against
aggressive play, the observed Bayesian rate was 68.8% versus binomial's 80%; this
is not a confirmed regression under the simultaneous bounds.

See league/runs/PHASE3_REPORT.md for the comparison and LEAGUE_GUIDE.md for
commands, frozen budgets, uncertainty methods and prospective human criteria.
Next is Phase 5, moved ahead of Phase 4 at the user's request on 21 November 2026.
Agree the browser app principles and remaining product choices above, then build
the local one-human-versus-bots version with persistent profiles, a lobby and a
basic game table. Phase 4 learning experiments and opponent adaptation follow later.

Still open for later phases: competition failure/timeouts, live-state save/resume,
numeric performance targets, ML methods/budget, human-study analysis/recruitment, and the app platform. No strength claim is made
by engine correctness or throughput results.

