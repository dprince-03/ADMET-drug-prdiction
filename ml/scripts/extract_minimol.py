"""Compute MiniMol embeddings for every TDC dataset and cache them to disk.

Runs in the MiniMol environment (`envs/minimol-requirements.txt`), NOT the training environment.
It imports nothing from `admet` for that reason -- graphium's pinned stack and this project's
torch cannot coexist, so this script stays standalone and talks to the rest of the project only
through the files it writes.

    <minimol-venv>/bin/python -I scripts/extract_minimol.py \
        --processed-dir ../data/processed --out-dir ../data/featurised

Writes `<out-dir>/<dataset>/minimol.npy`, shape `[n_molecules, 512]`, **in the row order of
`<processed-dir>/<dataset>.parquet`** -- the same convention every other molecule-level artefact
here already follows (`fingerprints.npy`, `graphs.pt`, `images.npy`). Folds are index lists into
it, so one copy on disk serves all five seeds. `minimol_smiles.json` goes alongside so the
alignment can be checked rather than assumed.

**Why this script also writes a provenance file.** Cached embeddings now sit between the model and
every result. Re-extracting with a different minimol version, a different environment or changed
extraction code silently changes the vectors, and every downstream number becomes incomparable to
the ones before it with nothing recording the change. So each run writes
`<out-dir>/minimol_provenance.json`: the minimol and torch versions, the commit this script was
run at, and a sha256 of every array written. `admet.featurisers.minimol_embed` reads it back into
the run record, next to `git_sha` and `data_hash`. Cheap now, impossible to reconstruct later.

MiniMol: Klaeser et al., arXiv:2404.14986. MIT (Graphcore Ltd, 2024). Third-party weights, used
under the reversal recorded in ADR-0014; every result from them is labelled as such.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

BATCH = 256
PROVENANCE_NAME = "minimol_provenance.json"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args],
        capture_output=True,
        text=True,
        check=True,
        cwd=Path(__file__).resolve().parent,
    ).stdout.strip()


def _git_sha() -> str:
    """The commit this extraction ran at, with `-dirty` when the tree is not clean."""
    try:
        sha = _git("rev-parse", "HEAD")
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "unknown"
    try:
        dirty = bool(_git("status", "--porcelain"))
    except (subprocess.CalledProcessError, FileNotFoundError):
        dirty = False
    return f"{sha}-dirty" if dirty else sha


def _rdkit_version() -> str:
    """Recorded because rdkit decides which molecules are representable, not just how.

    2026.09 rejects valence forms that 2023.09 accepts, so two extractions under different rdkits
    do not cover the same molecules even when both report success.
    """
    try:
        import rdkit

        return str(rdkit.__version__)
    except ImportError:
        return "unknown"


def _minimol_version() -> str:
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("minimol")
    except PackageNotFoundError:
        return "unknown"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--processed-dir", type=Path, default=Path("../data/processed"))
    parser.add_argument("--out-dir", type=Path, default=Path("../data/featurised"))
    parser.add_argument("--dataset", default="all", help="One dataset, or 'all'.")
    parser.add_argument("--smiles-column", default="smiles")
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Recompute datasets that already have an embedding array of the right length.",
    )
    args = parser.parse_args()

    import torch
    from minimol import Minimol  # slow, and pulls in graphium

    sources = sorted(Path(args.processed_dir).glob("*.parquet"))
    if args.dataset != "all":
        sources = [p for p in sources if p.stem == args.dataset]
    if not sources:
        print(f"no processed datasets matched {args.dataset}", file=sys.stderr)
        return 1

    out_root = Path(args.out_dir)
    provenance_path = out_root / PROVENANCE_NAME
    # Extracting one dataset must not drop the record of the other twenty-one.
    files: dict[str, dict[str, object]] = {}
    if provenance_path.is_file():
        previous = json.loads(provenance_path.read_text())
        if isinstance(previous.get("files"), dict):
            files = previous["files"]

    model = Minimol()
    started_all = time.monotonic()
    failures = 0

    for source in sources:
        frame = pd.read_parquet(source)
        if args.smiles_column not in frame.columns:
            print(f"skipping {source.stem}: no {args.smiles_column} column", file=sys.stderr)
            failures += 1
            continue
        smiles = [str(s) for s in frame[args.smiles_column]]
        out = out_root / source.stem / "minimol.npy"
        if not args.overwrite and out.is_file() and len(np.load(out, mmap_mode="r")) == len(smiles):
            print(f"{source.stem:<32} {len(smiles):>6} molecules   cached", flush=True)
            continue

        started = time.monotonic()
        vectors: list[np.ndarray] = []
        unrepresentable: list[str] = []
        for start in range(0, len(smiles), BATCH):
            chunk = smiles[start : start + BATCH]
            try:
                batch = model(chunk)
            except Exception:  # graphium raises AttributeError from its own collate
                # graphium drops a molecule its featuriser rejects and then fails to collate the
                # batch, with an error naming neither the molecule nor the cause. Re-run the chunk
                # one molecule at a time to find out which, and say so.
                batch = []
                for one in chunk:
                    try:
                        batch.extend(model([one]))
                    except Exception:  # same failure, now attributable to one molecule
                        unrepresentable.append(one)
            vectors.extend(v.detach().cpu().numpy().astype("float32") for v in batch)

        if unrepresentable or len(vectors) != len(smiles):
            # Never pad, drop or zero-fill. Dropping a row changes a TDC split (CLAUDE.md
            # section 2); a zero vector is a confident prediction for a molecule the encoder never
            # saw, and on a test row that is a wrong number nothing downstream can detect.
            print(
                f"{source.stem}: {len(smiles)} molecules but {len(vectors)} embeddings; "
                f"{len(unrepresentable)} unrepresentable -- refusing to write an array for this "
                "dataset. Molecules: " + ", ".join(unrepresentable[:10]),
                file=sys.stderr,
            )
            failures += 1
            continue

        matrix = np.stack(vectors).astype(np.float32)
        out.parent.mkdir(parents=True, exist_ok=True)
        np.save(out, matrix)
        (out.parent / "minimol_smiles.json").write_text(json.dumps(smiles, indent=0) + "\n")

        files[str(out.relative_to(out_root))] = {
            "sha256": _sha256(out),
            "n_rows": int(matrix.shape[0]),
            "dim": int(matrix.shape[1]),
        }
        elapsed = time.monotonic() - started
        print(
            f"{source.stem:<32} {len(smiles):>6} molecules {elapsed:>7.1f}s "
            f"({len(smiles) / max(elapsed, 1e-9):>6.1f}/s) -> {out.relative_to(out_root)}",
            flush=True,
        )

        # Rewritten after every dataset, so an interrupted run still describes what it did write.
        provenance_path.parent.mkdir(parents=True, exist_ok=True)
        provenance_path.write_text(
            json.dumps(
                {
                    "minimol_version": _minimol_version(),
                    "torch_version": torch.__version__,
                    "rdkit_version": _rdkit_version(),
                    "extraction_git_sha": _git_sha(),
                    "extraction_script": "ml/scripts/extract_minimol.py",
                    "smiles_column": args.smiles_column,
                    "batch_size": BATCH,
                    "embedding_dim": int(matrix.shape[1]),
                    "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
                    "files": files,
                },
                indent=2,
                sort_keys=True,
            )
            + "\n"
        )

    print(
        f"total {time.monotonic() - started_all:.1f}s; "
        f"{len(files)} arrays recorded in {provenance_path}"
    )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
