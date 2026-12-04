# Evaluation: bayesian-v1

Split: evaluation; suite: evaluation-v1; games: 1980.

Macro win rate: 57.1%. Equal weight per player count, then per table.

| Table | Players | Games | Wins | Win rate | Approx. 95% interval |
|---|---:|---:|---:|---:|---| 
| duel-random | 2 | 80 | 80 | 100.0% | 95.4%–100.0% |
| duel-probability | 2 | 80 | 74 | 92.5% | 84.6%–96.5% |
| duel-bayesian | 2 | 80 | 40 | 50.0% | 39.3%–60.7% |
| duel-conservative | 2 | 80 | 76 | 95.0% | 87.8%–98.0% |
| duel-aggressive | 2 | 80 | 55 | 68.8% | 57.9%–77.8% |
| duel-bluff | 2 | 80 | 75 | 93.8% | 86.2%–97.3% |
| mixed-3 | 3 | 180 | 132 | 73.3% | 66.4%–79.3% |
| mixed-4 | 4 | 320 | 134 | 41.9% | 36.6%–47.3% |
| mixed-5 | 5 | 500 | 206 | 41.2% | 37.0%–45.6% |
| bayesian-heavy-5 | 5 | 500 | 91 | 18.2% | 15.1%–21.8% |

Head-to-head rows form a candidate-versus-opponent matchup matrix; mixed tables are reported separately.
Seat/start-position breakdowns, diagnostics, seeds and versions are in report.json and games.jsonl.
Wilson intervals are descriptive, pointwise approximations. Promotion uses conservative simultaneous bounds.
Do not tune on evaluation outcomes; a new evaluation suite is needed after repeated selection on these seeds.
