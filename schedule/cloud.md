# Cloud scheduled tasks (replace the PC Task Scheduler)

Environment: claude-fund (Yahoo Finance + paper-api.alpaca.markets only).
Keys: ALPACA_API_KEY / ALPACA_SECRET_KEY set by the operator in the
environment settings, never in chat or in this repository.
Every run starts from a fresh clone, so every run ends with
`git add journal registry strategies && git commit && git push` to main.

| Japan time | Job |
|---|---|
| daily 07:13 | nightly research: data refresh, up to 5 hypotheses, code them |
| daily 08:23 | validator gates every untested strategy |
| Mon-Fri 09:47 New York (23:47 JST in winter, 22:47 in summer) | data refresh, paper market day orders after the open, brief-latest.md |
| Tue-Sat 00:17, 03:17, 06:17 | risk-officer + ops-monitor during US trading hours |
| Sunday 12:41 | re-test registry entries on new data |

Hourly checks of the paper were reduced to three per US session: positions
only change at the open, so the extra 21 runs a day would only cost usage.
