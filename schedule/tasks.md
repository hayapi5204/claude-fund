# Scheduled tasks (Listing 10), draft — not installed yet

Times are UTC as in the paper; Japan time in brackets.

| Cron (UTC) | Japan time | Seat | Job | Prompt |
|---|---|---|---|---|
| `0 0 * * *` | daily 09:00 | alpha-researcher, then quant-developer | nightly research | "Run research/data.py. Then use the alpha-researcher subagent to write up to 5 new hypotheses not already in journal/, one signal family each, and the quant-developer subagent to code each one in strategies/ using research/backtest.py only." |
| `0 3 * * *` | daily 12:00 | validator | gate new strategies | "Use the validator subagent to run the backtest-gates skill on every strategy in strategies/ that has no verdict in journal/ yet. Append approvals to registry/approved.json with stage \"paper\"." |
| `0 6 * * *` | daily 15:00 | orchestrator | morning brief | "Run python research/brief.py and summarize the brief in Japanese in 5 lines. Promote nothing." |
| `0 * * * *` | hourly | risk-officer, ops-monitor | limits and health | "Use the risk-officer subagent to check risk/limits.toml against the paper account, then the ops-monitor subagent for data freshness and engine health. Create KILL only if a check failed twice in a row." |
| `0 4 * * 0` | Sunday 13:00 | validator | re-test live ones | "Use the validator subagent to re-run backtest-gates on every registry entry with stage paper or later, on data through yesterday, and flag any that now fail." |

Rules for every task:
- Paper account only. No task may place an order outside the paper account,
  promote past paper, or edit risk/, signatures/ or any .env file.
- Every run ends by writing to journal/.
