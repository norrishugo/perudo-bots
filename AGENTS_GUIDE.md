# Basic non-ML agents

All six agents live in `perudo/agents.py`. They receive only an immutable
player observation and public events. None uses the engine's private hands,
game seed, opponent class or future rolls. No training or external libraries
are required.

## 1. RandomAgent

Chooses uniformly from the legal action list, including challenge. Uniform
over actions is deliberately weak: when many raises are available, the chance
of challenging is small, and large implausible bids are common. This is a
smoke-test baseline, not a model of a casual human player.

## 2. ProbabilityAgent

For a bid of quantity q on face f, count k matching dice in the agent's own
hand. With n unseen dice:

```text
P(bid true | own hand) = P(X >= q - k)
X ~ Binomial(n, p)
p = 1/6 for ones; 1/3 for any other face, because ones are wild.
```

The binomial calculation is exact when unseen dice retain their independent
fair-roll prior. This agent deliberately ignores information in opponents'
bids. If its own dice already satisfy the bid, the probability is 1; if even
all unseen dice could not satisfy it, the probability is 0.

Its action rule scores each legal bid by its probability of being true and
scores challenge by the probability the current bid is false. It takes the
highest score, breaking numerical ties randomly with its own seeded generator.

This is an immediate-safety heuristic. A bid's truth probability is not its
probability of winning the game, or even of surviving the round: the next
player may raise rather than challenge. Both informed agents use the same
action rule, so their principal difference is their estimate of hidden dice.

## 3. BayesianAgent

The agent keeps a probability distribution over possible **hand histograms**
for each opponent. For five dice there are 252 histograms rather than 7,776
ordered hands. The prior is multinomial: five identical dice are less probable
than a histogram that can arise in many orders.

For every bid in the current round, it applies Bayes' rule to the bidder's hand:

```text
posterior(hand) ∝ prior(hand) × product of P(observed bid | hand, preceding bid)
```

To define the likelihood, it assumes that an opponent scores all available
actions using the same naive binomial safety score described above. It then
models action choice as:

```text
P(action | hand) = (1 - epsilon) × softmax(beta × safety_score)[action]
                   + epsilon / number_of_legal_actions

Defaults: beta = 8; epsilon = 0.15.
```

The denominator includes **every legal alternative**, including challenge.
Thus a constrained raise is interpreted differently from a freely selected
opening bid. The uniform component permits bluffs and mistakes and keeps
posterior probabilities positive. Epsilon is a uniform-action mixture, not a
literal percentage of bids that are false.

The opponent's assumed score uses its candidate hand and a fair-dice prior
for everyone else's dice; it does not let that opponent know our actual dice.
Only that opponent's bids update its hand. Our own actions are not evidence
about another player's private dice. Repeated calls from the same opponent
each contribute a likelihood, conditioned on the preceding public bid.

For each face, the agent converts each opponent's posterior into a distribution
of matching dice, convolves those distributions, adds its own known matches,
and computes the bid's tail probability. Histograms preserve the relationship
between ones and other faces within each hand.

This is exact inference under the **assumed** model, which treats opponents'
hands independently after conditioning on the observed action sequence.
Real players may infer from each other, adapt, or bluff systematically; that
behavior is not represented. The fixed model is a soft, noisy approximation
even to ProbabilityAgent's greedy policy. BayesianAgent does not know which
agent it faces, learn bidding tendencies, or retain old dice across rounds.

Posteriors are reconstructed from the current observation's history, so
repeated decisions or event delivery cannot accidentally count a bid twice.
After rerolls, the empty history restores the prior. Public reveal events are
delivered by the runner but not used to fit parameters in this first version.

Useful inspection methods:

- `naive_probability(observation, bid)` gives the binomial baseline.
- `agent.probabilities(observation)` gives estimates for legal bids and the
  current bid, which is also needed when considering a challenge.
- `bayesian.hand_posteriors(observation)` returns per-seat normalized weights
  aligned with the `(histogram, prior_probability)` pairs in `hand_prior(n)`.
- Set `bluff=1` or `beta=0` to make calls uninformative. With empty history,
  Bayesian predictions agree with the naive calculation as well.

## Running games and comparisons

The protocol has `reset(seed)`, `choose_action(observation)` and
`on_event(event)` methods. The runner owns the engine, resets each separate
agent instance with an independent seed, and broadcasts public events to all
seats, including eliminated players. Invalid moves and agent errors stop the
run visibly; no competition forfeit or timeout policy is imposed.

```python
from perudo.agents import RandomAgent, ProbabilityAgent, BayesianAgent
from perudo.runner import play_game

result = play_game(
    [RandomAgent(), ProbabilityAgent(), BayesianAgent()],
    game_seed=42,
    agent_seeds=(101, 102, 103),
)
print(result.winner, result.rounds)
```

From the project folder (see README.md if Python is not on PATH):

```powershell
python -m perudo.runner --games 300 --output benchmarks/agents_mixed.json
python -m perudo.runner --agents probability bayesian --games 200 --output benchmarks/agents_head_to_head.json
python -m perudo.runner --agents random probability bayesian probability random --games 100
python -m unittest discover -s tests -v
```

Game counts must be divisible by table size. Entries rotate through seats,
with seat 0 opening, so every entry has the same number of starts. The runner
supports repeated agent types as separate entries. These are cyclic rotations,
not exhaustive permutations of opponents. Seeds reproduce outcomes for the
same code and Python version; wall-clock timings vary.

## Initial results, 19 November 2026

Using default parameters and master seed 20261119:

| Table | Games | Random wins | Probability wins | Bayesian wins |
|---|---:|---:|---:|---:|
| One of each agent | 300 | 0 (0%) | 34 (11.3%) | 266 (88.7%) |
| Probability vs Bayesian | 200 | — | 22 (11%) | 178 (89%) |

The JSON reports in `benchmarks/` include approximate 95% Wilson intervals,
seeding, seating, model parameters, action counts and elapsed time. These
small comparisons show an advantage against these particular weak baselines;
they do not establish strength against diverse strategies or humans. Parameters
were fixed before these runs, not tuned to these results. An adaptive opponent
or deliberate counter-strategy could expose weaknesses in both policies.

## Verification

The complete suite has 30 passing tests: the original 14 engine tests plus 16
agent/runner tests. Checks include binomial tails against enumerated dice,
multinomial weights, a separately enumerated one-die Bayes update, posterior
normalization, informative versus uninformative calls, history reset, no
double counting, legal actions, seeded replay, and public event delivery.
Complete mixed-agent games cover all supported player counts.

The Phase 2 follow-up adds the variants and archives below. The broader league
is now implemented; see LEAGUE_GUIDE.md. Learned opponent tendencies, ML and
an app remain future extensions.

## 4. Conservative, aggressive and bluff variants

These use the same own-hand binomial estimates as ProbabilityAgent. Names
describe their explicit heuristics, not a guarantee about resulting strength.

| Agent / CLI name | Default behaviour |
|---|---|
| `ConservativeAgent` / `conservative` | Smallest legal raise with truth probability at least 0.85; challenge if none qualifies. On an opening without a qualifying bid, use the original greedy policy. |
| `AggressiveAgent` / `aggressive` | Largest legal raise with truth probability at least 0.40; fall back to the original greedy policy if none qualifies. |
| `BluffAgent` / `bluff` | On eligible turns, a 0.20 chance of a uniformly selected legal bid with truth probability between 0.15 and 0.45; otherwise use the original greedy policy. |

Smallest/largest refer to the legal bidding order, including ones transitions,
not simply the quantity printed on the bid. Conservative/aggressive thresholds
are configurable with `min_probability=` in Python.

BluffAgent exposes `bluff_rate`, `min_truth`, `max_truth` and
`protect_challenge`. It suppresses its bluff override when the current bid's
probability of being false is at least 0.85. The underlying greedy policy still
decides the move in that case. The 20% rate is conditional on having eligible
bids and no protected challenge, not a guaranteed fraction of all moves.
Setting `bluff_rate=0` exactly restores the seeded ProbabilityAgent policy.
This is a simple plausibility-filtered bluff heuristic; it does not estimate
whether the next opponent will fold or challenge.

In 200 five-player games with balanced cyclic seating and master seed 20261119:

| Agent | Wins | Win rate |
|---|---:|---:|
| Probability | 23 | 11.5% |
| Bayesian | 156 | 78% |
| Conservative | 16 | 8% |
| Aggressive | 4 | 2% |
| Bluff | 1 | 0.5% |

Settings and approximate intervals are in `benchmarks/agents_variants.json`.
The aggressive and bluff defaults performed poorly in this table. They supply
different behaviours for future evaluation, not improvements over the original
agents. Parameters were not tuned after these results.

## Move-by-move records and verified replay

```powershell
python -m perudo.runner --agents probability bayesian conservative aggressive bluff --games 200
python -m perudo.runner --agents conservative aggressive bluff --games 3 --records-dir records/my_first_run
python -m perudo.records records/my_first_run/game_00000.json
```

Use a new record directory for a new run. Existing game files are never
overwritten. The Python interface accepts `play_game(..., record_path=Path(...))`
or `compare(..., records_dir=Path(...))`. Five examples are provided in
`benchmarks/example_games/`, with a corresponding summary JSON file.

The `perudo-record-1` JSON format stores rules version, actual starting seat,
game and policy seeds, agent classes and parameters, every seat/action/public
event, every challenge reveal, and the final result. A record is written only
after a successfully completed game; interrupted/failed games are not archived.
The observer-facing API is unchanged, and recording does not change outcomes.

Replay uses the actual dice in each round's reveal as prescribed rolls, rather
than regenerating them from seeds or rerunning policies. It validates legal
moves, every public event, and the final result, and rejects inconsistent or
incomplete records and unsupported versions. This verifies consistency, not
authenticity; an intentionally rewritten internally consistent record is not
detectable without signatures. Future rule versions need explicit migration.

Archives contain privileged seeds and later reveals: they are for post-game
inspection, not live agent input. Agents receive only their observation and
public events as they happen. During comparisons, entry order rotates by game
index; each file records the actual seat assignments through its agent list.

The full suite now has **39 passing tests**, adding threshold behaviour,
bluff bounds/frequency, protected turns, replay and recording equivalence for
2–5 players, inconsistent-record rejection and overwrite protection.
