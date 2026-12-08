# CLAUDE.md
## Mission
Find strategies that pass every gate in
skills/backtest-gates. Paper trade first.

## Hard rules
- Never place a live order without my approval.
- Never edit risk/ or any .env file.
- Every claim cites a file in data/ or journal/.
- Adjust prices for splits and dividends.
- Include delisted symbols in every universe.
- Log every hypothesis, passed or failed.

## Vocabulary
"approved" = passed all seven gates (Table IV).

## Data rules (Section IV-A)
- Timestamps are UTC. Each row carries `available_at`: the moment the
  information became public (daily bar = that day's 16:00 New York close).
- Raw files in data/raw/ are never edited by hand. Only research/data.py
  writes them.
- A universe comes from data/universe.csv (symbol, start, end), which keeps
  delisted symbols with their end date. Never build a universe from
  today's ticker list.
- A file that fails research/validate.py is moved to data/quarantine/ and
  named in the morning brief. Agents never read quarantined files.

## Broker
- Alpaca paper account only (ALPACA_PAPER_TRADE=true). Keys come from
  environment variables, never from chat or the repository.
- Research seats (alpha-researcher, quant-developer, validator) never call
  broker tools.

## Promotion ladder (Section VI-A)
backtest (all seven gates) -> paper (60 days) -> pilot (1-2% of capital)
-> scale. Nothing moves past paper unless signatures/<id>.txt exists, and
only the operator writes that folder (the guard hook blocks agents).
Demote from any stage at 2x the expected drawdown, or when the live Sharpe
falls below half the tested one.
