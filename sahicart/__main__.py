from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import evaluate, server
from .data import Catalog, demo_tables
from .llm import Model

ROOT = Path(__file__).resolve().parent.parent


def load_env():
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        if "=" in line and not line.strip().startswith("#"):
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main():
    parser = argparse.ArgumentParser(prog="sahicart", description="Eyewear shopping agent with a gatekeeper.")
    parser.add_argument("data", nargs="?", help="path to the Track 2 data zip or folder")
    parser.add_argument("--demo", action="store_true", help="run on generated sample data")
    parser.add_argument("--eval", action="store_true", help="run the evaluation set and exit")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if not args.data and not args.demo:
        parser.error("give the data zip or folder, or use --demo")
    load_env()
    data_dir = ROOT / "data" / "runtime"
    print("Loading data...", flush=True)
    if args.demo:
        catalog = Catalog(demo_tables())
        data_dir = ROOT / "data" / "demo"
    else:
        from .adapter import load_tables

        catalog = Catalog(load_tables(Path(args.data), ROOT / "data" / "unpacked"))
    print(json.dumps(catalog.describe()))
    if args.eval:
        report = evaluate.run(catalog, data_dir)
        print(json.dumps({k: v for k, v in report.items() if k not in ("failures", "log")}, indent=2))
        for failure in report["failures"][:10]:
            print("FAIL", failure["id"], failure["turns"], "->", failure["why"])
        return 0
    server.serve(catalog, data_dir, Model(), args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
