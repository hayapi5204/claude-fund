---
name: backtest-gates
description: Runs the seven validation gates on a strategy file and writes a verdict. Use before any strategy enters the registry.
---

1. Run the strategy only through research/backtest.py, with
   `python research/run_gates.py strategies/<id>.py data/raw/<SYMBOL>_1d.csv <id> validator`.
   If the file declares SYMBOLS, write `panel` in place of the bars file; an
   approved entry in registry/approved.json then has `symbols` (a list)
   instead of `symbol`. Gates and pass rules are the same. A round trip is one
   unit of capital bought and sold again, summed over the symbols.
2. Compute every statistic below, taking N from the journal's count of
   trials to date (count every hypothesis ever backtested, passed or failed).

   | # | Gate          | Test                         | Pass rule              |
   |---|---------------|------------------------------|------------------------|
   | 1 | No look-ahead | Fill at next bar's open      | Shift test passes      |
   | 2 | Sample size   | Round-trip trades            | 100 or more            |
   | 3 | Costs         | Fees and slippage x2         | Still profitable       |
   | 4 | Unseen data   | Last 30% held out            | Sharpe >= 0.5          |
   | 5 | Walk-forward  | Six rolling windows          | Profitable in 5 of 6   |
   | 6 | Significance  | t = SR * sqrt(years)         | t > 3.0                |
   | 7 | Selection bias| Deflated Sharpe (N trials)   | DSR >= 0.95            |

3. Write journal/<id>.json with each gate, its value, and PASS or FAIL,
   plus n_trials_to_date and ts (UTC). Approve only if all seven pass;
   the first failing gate goes in failed_gate.
