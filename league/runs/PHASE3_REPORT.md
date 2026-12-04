# Phase 3 evaluation results

Completed 19 November 2026: 3,960 games, 1,980 per candidate, using the locked evaluation-v1 suite and frozen baselines-v1 opponents.

Weighted win rate: **binomial 35.2%; Bayesian 57.1%**. Weighting is equal by player count, then equal by table within each count.

Bayesian's estimated macro gain is **21.8 percentage points**. The conservative simultaneous interval is **15.1 to 28.5 points**.

**Promotion verdict: inconclusive.** The macro improvement clears the predeclared two-point threshold, but the data do not rule out a loss greater than five points on every table. No table has a confirmed regression under these simultaneous bounds. The observed decline against aggressive play is a reason to investigate, not proof of a decline.

| Table             | Games per candidate | Binomial wins | Bayesian wins | Win-rate change |
| ----------------- | ------------------: | ------------: | ------------: | --------------: |
| duel-random       |                  80 |   80 (100.0%) |   80 (100.0%) |     +0.0 points |
| duel-probability  |                  80 |    39 (48.8%) |    74 (92.5%) |    +43.8 points |
| duel-bayesian     |                  80 |     9 (11.2%) |    40 (50.0%) |    +38.8 points |
| duel-conservative |                  80 |    60 (75.0%) |    76 (95.0%) |    +20.0 points |
| duel-aggressive   |                  80 |    64 (80.0%) |    55 (68.8%) |    -11.3 points |
| duel-bluff        |                  80 |    54 (67.5%) |    75 (93.8%) |    +26.2 points |
| mixed-3           |                 180 |    84 (46.7%) |   132 (73.3%) |    +26.7 points |
| mixed-4           |                 320 |    67 (20.9%) |   134 (41.9%) |    +20.9 points |
| mixed-5           |                 500 |    95 (19.0%) |   206 (41.2%) |    +22.2 points |
| bayesian-heavy-5  |                 500 |      1 (0.2%) |    91 (18.2%) |    +18.0 points |

The Bayesian agent is stronger on this benchmark average, but these are fixed opponents, not evidence of human-level or universally superior play. The 18.2% result against four identical Bayesian opponents is compatible with the 20% equal-seat reference.

The full rule requires ruling out regressions, not merely failing to detect them. Conservative bounds remain wide on 80-game duels—even where both agents beat random play in every game. The evaluation size and thresholds were not changed after seeing these results.

## Saved artifacts

- [Binomial report](probability-v1-evaluation/report.md)
- [Bayesian report](bayesian-v1-evaluation/report.md)
- [Regression comparison with simultaneous bounds](phase3_comparison.json)

Each run directory also contains report.json (seat/start breakdowns and diagnostics), metadata.json (versions and hashes), and games.jsonl (lineups, seeds and outcomes). The evaluation is reproducible; timing measurements vary with hardware and concurrent load.

## Next step

Phase 3 is implemented and tested (47 passing tests). Phase 4 can use the frozen baselines and separate training/tuning schedules. Before any promotion claim, predeclare a larger confirmation suite; do not adaptively add games to these results or tune on the evaluation seeds. Investigate sensitivity to aggressive bidding during tuning, without treating this exploratory finding as confirmed.
