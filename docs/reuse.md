# What we can reuse from Table V

Rule (Section IV-F): read first, check each license, and re-run any claimed
performance through our seven gates. A copied idea counts as a trial.

| Repository | What we take | Where it goes | Status | License |
|---|---|---|---|---|
| TauricResearch/TradingAgents | Prompts for analyst / debate / risk roles | ideas for .claude/agents/*.md | read only | Apache-2.0 |
| virattt/ai-hedge-fund | Investor-persona prompts as hypothesis sources | alpha-researcher inputs | read only | MIT |
| HKUDS/Vibe-Trading | Skill layouts for data and reports | .claude/skills/ | read only | MIT |
| roan-maverick/ai-trading-strategy-agents | Strategy-swarm loop; we keep our own gates | nightly loop design | read only | MIT |
| roan-maverick/MIT-trader-skill | Sizing and risk checklists | cross-check of backtest-gates and Section V sizing | read only | unclear (NOASSERTION), read the license text first |
| stefan-jansen/machine-learning-for-trading | Feature and walk-forward examples | research/ helpers later | read only | MIT |
| roan-maverick/tradingview-indicator-for-ai-agents | Candle-to-JSON webhook format | optional data source later | not needed yet | MIT |
| ccxt/ccxt | Crypto exchange data client | research/data.py, when we add crypto | install from PyPI when needed | MIT |
| nautechsystems/nautilus_trader | Same-code backtest and live engine | reference for step 4 (Rust engine) | read only | LGPL-3.0 (keep as a separate dependency, do not copy code in) |
| alpacahq/alpaca-mcp-server | Paper orders and account data via MCP | .mcp.json (already set to paper) | used now | MIT |

Nothing has been copied into this repository. Licenses read from the GitHub
API on 2026-12-08.
