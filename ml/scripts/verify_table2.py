"""Check `configs/minimol_table2.yaml` against the MiniMol paper's own Table 2, by machine.

    curl -sSL -o <dir>/2404.14986v1.html https://arxiv.org/html/2404.14986v1
    python -I scripts/verify_table2.py --paper <dir>/2404.14986v1.html

Exit status 0 if every recorded value matches the paper, 1 otherwise.

**Why this exists.** On 2026-12-25 a result in this repository was reported as a reproduction
failure because a reference figure was taken from a live web page that was serving another
benchmark's leaderboard. The correction was to record the paper's values instead -- but a
hand-transcribed table is itself a second-hand source, and on 2026-12-26 the MolE column reached
this repository as a *relayed* transcription, one step further removed again. The response to
"don't trust a transcription" cannot be another transcription. So the table is parsed from the
paper and compared field by field, and the comparison is repeatable by anyone with the URL.

The paper's HTML is read strictly as untrusted input: its path is an argument, it is expected to
live in a directory of its own, and this script should be run under `python -I`.

Table 2's layout, with the group label present only on the first row of each ADME group:

    [group] | Name | Size | Metric | SOTA Result | MolE Result | Rank | MiniMol Result | Rank
"""

from __future__ import annotations

import argparse
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

import yaml

#: The arXiv HTML prints the glyph and the LaTeX macro together: `0.276 ±\pm .005`.
MACRO = re.compile(r"\\[a-zA-Z]+")
PM = "\u00b1"
SCORE = re.compile(rf"^([0-9]+(?:\.[0-9]+)?)\s*{PM}\s*(\.[0-9]+|[0-9]+(?:\.[0-9]+)?)$")
INTEGER = re.compile(r"^[0-9]+$")
METRICS = ("MAE", "AUROC", "AUPRC", "Spearman")

#: Our endpoint keys against Table 2's own dataset names, reduced to letters and digits.
ALIAS = {
    "caco2_wang": "caco2wang",
    "bioavailability_ma": "bioavailabilityma",
    "lipophilicity_astrazeneca": "lipophilicityaz",
    "solubility_aqsoldb": "solubilityaqsoldb",
    "hia_hou": "hiahou",
    "pgp_broccatelli": "pgpbroccatelli",
    "bbb_martins": "bbbmartins",
    "ppbr_az": "ppbraz",
    "vdss_lombardo": "vdsslombardo",
    "cyp2c9_veith": "cyp2c9veith",
    "cyp2d6_veith": "cyp2d6veith",
    "cyp3a4_veith": "cyp3a4veith",
    "cyp2c9_substrate_carbonmangels": "cyp2c9substrate",
    "cyp2d6_substrate_carbonmangels": "cyp2d6substrate",
    "cyp3a4_substrate_carbonmangels": "cyp3a4substrate",
    "half_life_obach": "halflifeobach",
    "clearance_hepatocyte_az": "clearancehepatocyte",
    "clearance_microsome_az": "clearancemicrosome",
    "ld50_zhu": "ld50zhu",
    "herg": "herg",
    "ames": "ames",
    "dili": "dili",
}


class _Tables(HTMLParser):
    """Every table on the page, as lists of cell strings."""

    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self._table: list[list[str]] | None = None
        self._row: list[str] = []
        self._cell: list[str] = []
        self._in_cell = False

    def handle_starttag(self, tag: str, attrs: object) -> None:  # noqa: ARG002
        if tag == "table":
            self._table = []
        elif tag == "tr":
            self._row = []
        elif tag in {"td", "th"}:
            self._in_cell, self._cell = True, []

    def handle_endtag(self, tag: str) -> None:
        if tag == "table":
            if self._table:
                self.tables.append(self._table)
            self._table = None
        elif tag == "tr":
            if self._row and self._table is not None:
                self._table.append(self._row)
        elif tag in {"td", "th"}:
            self._in_cell = False
            self._row.append(" ".join("".join(self._cell).split()))

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cell.append(data)


def parse_score(cell: str) -> tuple[float, float] | None:
    """`0.276 ±\\pm .005` -> `(0.276, 0.005)`; anything else -> `None`."""
    match = SCORE.match(" ".join(MACRO.sub(" ", cell).split()))
    if match is None:
        return None
    std = match.group(2)
    return float(match.group(1)), float(f"0{std}" if std.startswith(".") else std)


def normalise(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def find_table2(tables: list[list[list[str]]]) -> list[list[str]]:
    """Table 2 is the one naming the TDC datasets and carrying a Size column."""
    for table in tables:
        flat = " ".join(" ".join(row) for row in table)
        if "Size" in flat and all(n in flat for n in ("Bioavailability", "Pgp", "DILI")):
            return table
    raise ValueError("Table 2 not found: no table names the TDC datasets and a Size column")


def read_table2(path: Path) -> dict[str, dict[str, object]]:
    """`{normalised dataset name: {size, sota, mole, minimol}}` for all 22 rows."""
    parser = _Tables()
    parser.feed(path.read_text(encoding="utf-8", errors="replace"))

    rows: dict[str, dict[str, object]] = {}
    for cells in find_table2(parser.tables):
        scores = [s for cell in cells if (s := parse_score(cell))]
        if len(scores) < 3:
            continue
        # The group label shifts the name's index, so anchor on the Metric cell.
        metric_at = next((i for i, c in enumerate(cells) if any(m in c for m in METRICS)), None)
        if metric_at is None or metric_at < 2:
            raise ValueError(f"row with scores but no locatable Metric cell: {cells}")
        name, size = cells[metric_at - 2], cells[metric_at - 1].replace(",", "")
        if INTEGER.match(name):
            raise ValueError(f"name cell parsed as a number, layout changed: {cells}")
        rows[normalise(name)] = {
            "size": int(size),
            "sota": scores[0],
            "mole": scores[1],
            "minimol": scores[2],
        }
    if len(rows) != 22:
        raise ValueError(f"expected 22 data rows in Table 2, parsed {len(rows)}")
    return rows


def main() -> int:
    argp = argparse.ArgumentParser(description=__doc__)
    argp.add_argument("--paper", type=Path, required=True, help="Saved arXiv HTML of the paper.")
    argp.add_argument("--config", type=Path, default=Path("configs/minimol_table2.yaml"))
    args = argp.parse_args()

    paper = read_table2(args.paper)
    recorded = yaml.safe_load(args.config.read_text())["benchmarks"]

    checked = 0
    problems: list[str] = []
    for key, entry in recorded.items():
        row = paper.get(ALIAS.get(key, normalise(key)))
        if row is None:
            problems.append(f"{key}: no matching row in Table 2")
            continue
        pairs = (
            ("sota", (entry["sota_jan2024"], entry["sota_std"]), row["sota"]),
            ("mole", (entry["mole"], entry["mole_std"]), row["mole"]),
            ("minimol", (entry["minimol"], entry["minimol_std"]), row["minimol"]),
        )
        for label, ours, theirs in pairs:
            checked += 1
            if tuple(round(v, 3) for v in ours) != tuple(round(v, 3) for v in theirs):  # type: ignore[union-attr]
                problems.append(
                    f"{key} [{label}]: recorded {ours[0]}+/-{ours[1]}, "
                    f"paper {theirs[0]}+/-{theirs[1]}"  # type: ignore[index]
                )
        checked += 1
        if int(entry["size"]) != row["size"]:
            problems.append(f"{key} [size]: recorded {entry['size']}, paper {row['size']}")

    print(f"Table 2: {len(paper)} rows parsed from {args.paper.name}")
    print(f"checked {checked} values across {len(recorded)} endpoints")
    if problems:
        print(f"\n{len(problems)} MISMATCHES:")
        for problem in problems:
            print(f"  {problem}")
        return 1
    print("all recorded values match the paper")
    return 0


if __name__ == "__main__":
    sys.exit(main())
