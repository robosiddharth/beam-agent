"""Stage the native agent with optional prebuilt legacy frontend products."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.bundles.native import stage_native


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True)
    parser.add_argument("--ref", default="HEAD")
    parser.add_argument("--cache", type=Path, help="persistent uv build cache")
    parser.add_argument("--tui", type=Path)
    parser.add_argument("--web", type=Path)
    args = parser.parse_args(argv)
    if bool(args.tui) != bool(args.web):
        parser.error("supply both --tui and --web products, or neither for a backend-only payload")
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    (out / "manifest.json").unlink(missing_ok=True)
    if args.tui is not None:
        args.frontends = {"tui": args.tui.resolve(), "web": args.web.resolve()}
    return stage_native(args)


if __name__ == "__main__":
    raise SystemExit(main())
