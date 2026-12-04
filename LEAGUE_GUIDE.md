# League and evaluation

Phase 3 adds a persistent, reproducible evaluation system. It runs one candidate
against frozen opponents across several table compositions, saves each game’s
schedule and result, and compares candidate versions without overwriting earlier
runs. The quick `perudo.runner` tool remains available for exploratory games.

## Files and commands

| Location                           | Purpose                                                                         |
| ---------------------------------- | ------------------------------------------------------------------------------- |
| `league/checkpoints/baselines-v1/` | Frozen Python source for the six Phase 2 agents, with source and engine hashes. |
| `league/candidates/`               | Candidate IDs, checkpoint references, classes and parameters.                   |
| `league/suites/`                   | Separate locked training, tuning and evaluation configurations.                 |
| `league/runs/`                     | Append-only run directories with metadata, per-game results and reports.        |
| `perudo/league.py`                 | Scheduler, measurement, reports and regression checks.                          |

From the project folder, with Python available (see README.md for the bundled
Windows executable):

```powershell
python -m perudo.league run --suite league/suites/tuning-v1.json --candidate league/candidates/bayesian-v1.json --output league/runs/bayesian-tuning-new
python -m perudo.league run --suite league/suites/evaluation-v1.json --candidate league/candidates/bayesian-v1.json --output league/runs/bayesian-evaluation-new
python -m perudo.league compare league/runs/probability-v1-evaluation/report.json league/runs/bayesian-v1-evaluation/report.json --output league/runs/comparison-new.json
```

Use a new output directory or comparison filename each time. The supplied
evaluation runs are already complete examples; do not overwrite them.

### Freezing future policies

After changing an agent, create a new checkpoint ID:

```powershell
python -m perudo.checkpoints baselines-v2
```

This copies the current agents source and writes a manifest. Create a candidate
JSON pointing to it, using a distinct candidate ID, and leave older snapshots
intact. Parameters may also distinguish candidates without changing source:

```json
{
  "id": "bluff-low-rate-v1",
  "policy": {
    "checkpoint": "baselines-v1",
    "class": "BluffAgent",
    "parameters": {"bluff_rate": 0.1}
  }
}
```

Snapshots load their own source, not current live agent implementations. All
snapshots share the engine API; an engine-source mismatch is rejected until an
explicit migration/versioning step. This is intentionally stricter than merely
checking the rules-version string. The loader currently supports the six known
agent classes; a new ML class or external model artifacts will require extending
the checkpoint format/loader. Checkpoints are trusted local Python code, not a
safe way to execute an untrusted third-party bot.

Source hashes detect accidental edits; they are not signatures or OS-level
immutability. The manifest records code hashes and rules compatibility. The
report separately stores runtime and evaluation-code hashes.

## Frozen suite v1

All suites have the same reference opponent set: random, probability, Bayesian,
conservative, aggressive and bluff. Their source is frozen in `baselines-v1`.
The three splits have separate IDs and random-stream namespaces:

| Split | Cycles per table | Games per candidate | Intended use |
|---|---:|---:|---|
| Training | 1 | 99 | Configuration/sampling template for future training; no learning loop exists yet. |
| Tuning | 2 | 198 | Development experiments and parameter selection. |
| Evaluation | 20 | 1,980 | Held-out comparison after selecting a candidate. |

Opponents may be shared between splits; dice and policy-seed schedules are not.
This is a holdout of game randomness, not a claim of generalization to entirely
unseen strategies. Diverse future opponents and human evaluations are still
necessary. Do not tune using evaluation results. Repeated adaptive selection on
these evaluation seeds requires retiring the suite and reserving a new one.

Every suite JSON has a canonical-content SHA-256 lock next to it. Whitespace
changes are harmless; content changes fail validation. To change a benchmark,
create a new ID/file and lock rather than silently updating the existing one.
Locks are generated with `perudo.checkpoints.canonical_hash(suite)`.

### Tables and balancing

| Table family            | Opponents                                | Evaluation games per table |
| ----------------------- | ---------------------------------------- | -------------------------: |
| Six head-to-head tables | One of each frozen baseline              |                         80 |
| Mixed 3-player          | Probability, bluff                       |                        180 |
| Mixed 4-player          | Conservative, aggressive, Bayesian       |                        320 |
| Mixed 5-player          | Probability, Bayesian, aggressive, bluff |                        500 |
| Bayesian-heavy 5-player | Four separate Bayesian instances         |                        500 |

Each cycle contains every candidate-seat × starting-seat pair. For n players
there are n² games per cycle. Other opponents are independently shuffled across
the remaining seats; they are not guaranteed to cover every permutation at
finite sample size. Repeated opponent types use separate instances and seeds.

Candidate IDs deliberately produce separate game and policy RNG streams.
Comparisons therefore use **independent** games, not claimed matched dice after
policies diverge. A stable candidate ID and unchanged suite reproduce the same
schedule. Reusing an ID with a changed policy is discouraged; comparisons reject
identical candidate IDs because their uncertainty calculation assumes independent
streams. No RNG seeds or other agents' private observations reach the candidate.

## What the reports measure

`report.md` gives the matchup table. `report.json` additionally contains each
table's seat and relative starting-position breakdown, counts and diagnostics:

- Full-game win rate and descriptive pointwise 95% Wilson intervals.
- Mean game length and candidate final dice.
- Dice lost per round in which the candidate was still active.
- Challenge accuracy, including its denominator; null if there were no challenges.
- Mean decision latency. Timing includes inference and cold-cache work and varies
  with machine load; it is not used as a strength or promotion criterion.

Head-to-head rows make a candidate-versus-reference matchup matrix. Multiplayer
rows describe the full table composition, not implied pairwise win probabilities.
Two candidate reports compare those same rows directly.

The supplementary macro score weights **each player count equally**, then each
table equally within that player count. Thus six duel rows do not dominate the
mixed multiplayer formats, and the two five-player tables share that format's
weight. It is an explicit benchmark average, not a universal playing-strength
rating. Always inspect the per-table results.

`games.jsonl` retains each lineup, candidate seat, starter, seeds, outcome and
diagnostics. `metadata.json` is written before simulation; `report.json` with
`complete: true` appears only after all games finish. Failed/aborted runs keep
their completed game rows but have no complete report and cannot be promoted.
Resume is not implemented; rerun to a new directory.

These compact league logs are not per-move replay files. Use the existing
runner's `--records-dir` for detailed game archives. Saved seeds and verified
policy versions permit same-environment league reproduction. Cross-runtime
archival reproduction should use the prescribed-roll game-record format.

## Regression and promotion criteria

The v1 thresholds were fixed before the first league evaluation:

- Confidence error budget alpha = 0.05 per two-report comparison.
- Require a supported macro gain **greater than 0.02** (two percentage points).
- Rule out a loss **greater than 0.05** on **every** table.
- Never automatically replace an incumbent or alter a checkpoint.

The comparison uses independent-game Hoeffding bounds and a union bound across
all table differences plus the macro difference. Macro bounds use the declared
table weights. This is conservative and valid for different per-seat game win
probabilities under the independent-game model. It does not treat two dependent
observations from one match as independent games. Wilson intervals in the report
are descriptive only and do not drive promotion.

Outputs are:

- `promote`: the macro lower bound clears the gain threshold and every table's
  lower bound rules out a loss beyond the allowed margin.
- `regression`: at least one table's upper bound is below the loss margin.
- `inconclusive`: neither condition is established. This does **not** mean equal
  strength, and lack of a confirmed regression is not proof of no regression.

The comparison rejects different suites, opponents, evaluation code, incomplete
runs or tuning/training reports. It does not pool unrelated configurations.
Alpha covers one fixed comparison; repeatedly testing many candidates or choosing
when to stop can invalidate that guarantee. Do not keep adding games until a
threshold happens to pass. Plan a new, fixed-size evaluation in advance.

The 1,980-game budget is a practical initial comparison size, not a power guarantee
for two-point improvements or five-point noninferiority. Especially with only
80 games per duel, conservative bounds can be wide. An inconclusive promotion is
expected for some strong candidates; use tuning evidence to design a separately
versioned larger confirmation suite rather than weakening criteria after results.

## Human-success criterion for the later app phase

The project cannot establish “beats anyone” with a finite sample. The operational
default is superiority to a **predeclared experienced-player cohort**, reported
separately for each player count 2–5:

1. Freeze the candidate before data collection. One AI seat faces experienced
   humans; balance AI seat and starting position.
2. Plan 200 games per format, at least 10 distinct humans overall and at least
   20 table sessions per format. Include repeat sessions so humans can adapt;
   record participants, sessions and prior bot exposure.
3. Require the lower simultaneous 95% confidence bound on AI win rate to exceed
   the equal-seat reference 1/n in **each** format before a broad cohort claim.
   Also report later-session performance separately.
4. Human games are not independent because participants recur. Before collection,
   finalize an analysis using participant/session clustering and a fixed sample
   plan with the actual recruitment structure. Do not use the bot runner's
   independent-game intervals for that claim.

This is a documented planning default, not a claim that a study has been run or
that 200 games ensures adequate power. Recruitment, the precise clustering
analysis and consent/logging details remain future app/study decisions. Change
this protocol explicitly before collecting confirmatory data if needed.

## Validation

The full suite has 47 passing tests. Phase 3 checks cover all seat/start pairs,
split/candidate stream separation, source freezing versus live policy edits,
tamper detection, parameter validation, persistent/reproducible results,
elimination-aware metrics, promotion/regression/inconclusive cases and refusal
to compare incompatible reports.
