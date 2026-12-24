"""Usage: python research/run_gates.py <strategy_file.py> <bars.csv> <id> [author]
For a strategy that declares SYMBOLS (research/panel.py), write the word
panel in place of <bars.csv>: the files follow from SYMBOLS.
Runs the seven gates and writes journal/<id>.json."""
import importlib.util, json, os, sys
from datetime import datetime, timezone
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from gates import run_gates
from panel import load_panel, panel_path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_bars(mod, csv):
    """The bars, or the panel of a multi-symbol strategy, and the files read."""
    symbols = getattr(mod, "SYMBOLS", None)
    if (symbols is not None) != (csv == "panel"):
        raise SystemExit("write 'panel' for a strategy with SYMBOLS, a bars file for any other")
    if symbols is None:
        return pd.read_csv(csv, index_col=0, parse_dates=True), [csv]
    return load_panel(symbols), [panel_path(s) for s in symbols]


def main(path, csv, sid, author="validator"):
    spec = importlib.util.spec_from_file_location("strategy", path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    bars, files = load_bars(mod, csv)
    jdir = os.path.join(ROOT, "journal")
    res = run_gates(mod.signal, bars, jdir)
    rec = {"id": sid, "author": author, "inputs": [os.path.relpath(f, ROOT)
           for f in files + [path]], **res,
           "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    with open(os.path.join(jdir, f"{sid}.json"), "w") as f:
        json.dump(rec, f, indent=2)
    print(json.dumps(rec, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:])
