# ml

Python lives only here. Training, evaluation, and the inference service.

```bash
uv sync --extra dev --python 3.11     # create .venv and install
uv run admet --help
uv run pytest
uv run ruff check . && uv run mypy
```

## Why the dependency pins look dated

`PyTDC` governs the stack. It pins `rdkit <2024.3.1`, `numpy <2` and `pandas <3`, and hard-depends
on `cellxgene-census`, which pins `pyarrow <13` on macOS. Those constraints propagate.

We accept them. [ADR-0003](../docs/adr/0003-tdc-as-data-source.md) makes TDC the sole ADMET label
source so results are comparable with a published leaderboard, and running the RDKit that PyTDC was
tested against is part of that bargain. Everything this project asks of RDKit — SMILES parsing,
canonicalisation, InChIKey, Morgan fingerprints, the descriptor set, Bemis–Murcko scaffolds — has
been stable for years.

Two consequences worth knowing:

- **Python 3.11 is required, not preferred.** RDKit in PyTDC's permitted range publishes no wheels
  past cp312. CR-1 turns out to be load-bearing.
- **The lockfile targets Linux only**, a stated deviation from NFR-8. Training runs on Ubuntu
  ([03-ARCHITECTURE](../docs/03-ARCHITECTURE.md) §8); a macOS checkout must re-resolve.

## Layout

See [08-REPO-STRUCTURE](../docs/08-REPO-STRUCTURE.md). `src/admet/` is the package; nothing is
imported from `notebooks/`.
