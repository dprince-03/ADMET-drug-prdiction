"""Compute MiniMol embeddings for every TDC fold and cache them to Parquet.

Runs in the MiniMol environment (`envs/minimol-requirements.txt`), NOT the training environment.
It imports nothing from `admet` for that reason -- graphium's pinned stack and this project's
torch cannot coexist, so this script stays standalone and talks to the rest of the project only
through the files it writes.

    VIRTUAL_ENV=.venv-minimol uv run --no-project python scripts/extract_minimol.py \
        --processed-dir ../data/processed --out-dir ../data/featurised

Writes `<out-dir>/<dataset>/minimol_<split>.parquet`, one row per molecule, carrying the SMILES
alongside the vector so the ordering can be checked rather than assumed.

MiniMol: Klaeser et al., arXiv:2404.14986. MIT (Graphcore Ltd, 2024). Third-party weights, used
under the reversal recorded in ADR-0014; every result from them is labelled as such.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import pandas as pd

BATCH = 256


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--processed-dir", type=Path, default=Path("../data/processed"))
    parser.add_argument("--out-dir", type=Path, default=Path("../data/featurised"))
    parser.add_argument("--dataset", default="all", help="One dataset, or 'all'.")
    parser.add_argument("--smiles-column", default="Drug")
    args = parser.parse_args()

    from minimol import Minimol  # imported late: it is slow and pulls in graphium

    model = Minimol()

    sources = sorted(Path(args.processed_dir).glob("*.parquet"))
    if args.dataset != "all":
        sources = [p for p in sources if p.stem == args.dataset]
    if not sources:
        print(f"no processed datasets matched {args.dataset}", file=sys.stderr)
        return 1

    for source in sources:
        frame = pd.read_parquet(source)
        if args.smiles_column not in frame.columns:
            print(f"skipping {source.stem}: no {args.smiles_column} column", file=sys.stderr)
            continue
        for split, rows in frame.groupby("split"):
            smiles = [str(s) for s in rows[args.smiles_column]]
            started = time.monotonic()
            vectors = []
            for start in range(0, len(smiles), BATCH):
                vectors.extend(model(smiles[start : start + BATCH]))
            out = Path(args.out_dir) / source.stem / f"minimol_{split}.parquet"
            out.parent.mkdir(parents=True, exist_ok=True)
            pd.DataFrame(
                {
                    "smiles": smiles,
                    "embedding": [v.detach().cpu().numpy().astype("float32") for v in vectors],
                }
            ).to_parquet(out, index=False)
            print(
                f"{source.stem:<32} {split!s:<6} {len(smiles):>6} molecules "
                f"{time.monotonic() - started:>6.1f}s -> {out}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
