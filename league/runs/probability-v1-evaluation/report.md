# Evaluation: probability-v1

Split: evaluation; suite: evaluation-v1; games: 1980.

Macro win rate: 35.2%. Equal weight per player count, then per table.

| Table | Players | Games | Wins | Win rate | Approx. 95% interval |
|---|---:|---:|---:|---:|---| 
| duel-random | 2 | 80 | 80 | 100.0% | 95.4%–100.0% |
| duel-probability | 2 | 80 | 39 | 48.8% | 38.1%–59.5% |
| duel-bayesian | 2 | 80 | 9 | 11.2% | 6.0%–20.0% |
| duel-conservative | 2 | 80 | 60 | 75.0% | 64.5%–83.2% |
| duel-aggressive | 2 | 80 | 64 | 80.0% | 70.0%–87.3% |
| duel-bluff | 2 | 80 | 54 | 67.5% | 56.6%–76.8% |
| mixed-3 | 3 | 180 | 84 | 46.7% | 39.5%–53.9% |
| mixed-4 | 4 | 320 | 67 | 20.9% | 16.8%–25.7% |
| mixed-5 | 5 | 500 | 95 | 19.0% | 15.8%–22.7% |
| bayesian-heavy-5 | 5 | 500 | 1 | 0.2% | 0.0%–1.1% |

Head-to-head rows form a candidate-versus-opponent matchup matrix; mixed tables are reported separately.
Seat/start-position breakdowns, diagnostics, seeds and versions are in report.json and games.jsonl.
Wilson intervals are descriptive, pointwise approximations. Promotion uses conservative simultaneous bounds.
Do not tune on evaluation outcomes; a new evaluation suite is needed after repeated selection on these seeds.
