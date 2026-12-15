"""Usage: python research/run_gates.py <strategy_file.py> <bars.csv> <id> [author]
Runs the seven gates and writes journal/<id>.json."""
import importlib.util, json, os, sys
from datetime import datetime, timezone
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from gates import run_gates
from context import bind

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main(path, csv, sid, author="validator"):
    spec = importlib.util.spec_from_file_location("strategy", path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    bars = pd.read_csv(csv, index_col=0, parse_dates=True)
    jdir = os.path.join(ROOT, "journal")
    names = list(getattr(mod, "INPUTS", []))
    strategy = bind(mod.signal, names) if names else mod.signal
    res = run_gates(strategy, bars, jdir)
    extra = getattr(strategy, "input_files", [])
    rec = {"id": sid, "author": author, "inputs": [os.path.relpath(csv, ROOT),
           os.path.relpath(path, ROOT)] + extra, **res,
           "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    with open(os.path.join(jdir, f"{sid}.json"), "w") as f:
        json.dump(rec, f, indent=2)
    print(json.dumps(rec, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:])
