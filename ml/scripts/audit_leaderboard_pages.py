"""Audit the TDC ADMET leaderboard pages against each other for duplicated tables.

Run after downloading the 22 pages:

    python -I scripts/audit_leaderboard_pages.py --pages <dir> --out results/leaderboard_audit.csv

**Why this exists.** On 2026-12-25 the live `04bioav` (Bioavailability_Ma) page was found to be
showing figures that disagree with MiniMol's own paper by 0.243 AUROC, and all 16 rows of the
Pgp_Broccatelli leaderboard appear on it with identical score, identical standard deviation and
identical relative order. One bad page is an incident. The method that proved it generalises, so
it is run over every pair: two benchmarks measured on different molecules cannot produce the same
(score, std) pairs to three decimal places except by sharing a source.

What is reported per pair is the number of shared `(score, std)` values and, more tellingly,
whether one page's rows are a *subsequence* of the other's in order -- which is what a page
serving another's table looks like once later submissions are interleaved.

**WHAT COUNTS AS A DISCREPANCY, and why run noise matters to that.** Measured 2026-12-27 over
three configurations, two runs each, same endpoint and seed: `dnn` and `minimol` reproduced
**bit-exactly** (delta 0.000000), while `fusion_all`, which trains a GINE branch, moved by
**0.0365** -- 78% of its own cross-seed sd. The nondeterminism is the graph branch; the rest of the
pipeline is reproducible.

So the floor is **model-class-specific, and it lands on the reference side here.** Our own
fingerprint and frozen-embedding numbers carry no run noise at all. But a published figure from a
*trained graph network* -- MiniMol is GINE -- plausibly carries the ~0.037 kind of variation, which
its authors neither measured nor reported. **A reproduction differing from such a figure by a few
hundredths is not evidence of a discrepancy**, because of the uncertainty on their number.

That *strengthens* the contamination finding rather than weakening it. The `04bioav` page
disagreed with MiniMol's own paper by **0.243 AUROC** -- an order of magnitude above run noise, so
it cannot be explained as reproduction variance. Meanwhile the small gaps that this project
previously treated as reproduction failures sit at or below that floor, and the one that was
written up as a failure turned out to be within 0.021 of the paper's value -- inside that band. The same measurement
disposes of the small gaps and leaves the large one standing.

Two axes are checked, because a page can be internally consistent and still wrong:

1. **Pages against each other** -- duplicated tables, as above.
2. **Each page against a published source** -- `configs/minimol_table2.yaml`, MiniMol's own
   reported results for all 22 endpoints. Where a live page's MiniMol entry disagrees with
   MiniMol's paper by more than `--tolerance`, it is flagged. A website is a second-hand source;
   the paper is the first-hand one.
"""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

import pandas as pd

#: `0.938 ± 0.002`, `0.818 ± 0.000`, `7.44 ± 0.30`. The separator varies in encoding.
SCORE = re.compile(r"^\s*([0-9]*\.?[0-9]+)\s*(?:±|\+/-|&plusmn;|&#177;)\s*([0-9]*\.?[0-9]+)\s*$")


@dataclass(frozen=True)
class Row:
    method: str
    score: float
    std: float

    @property
    def value(self) -> tuple[float, float]:
        """What is compared. The method name is deliberately not part of it: a duplicated table
        is detectable from the numbers alone, and names can legitimately recur across benchmarks.
        """
        return (self.score, self.std)


class _TableParser(HTMLParser):
    """Collect table cells. The pages are plain server-rendered HTML with one leaderboard each."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._row: list[str] = []
        self._cell: list[str] = []
        self._in_cell = False

    def handle_starttag(self, tag: str, attrs: object) -> None:  # noqa: ARG002
        if tag in {"td", "th"}:
            self._in_cell = True
            self._cell = []
        elif tag == "tr":
            self._row = []

    def handle_endtag(self, tag: str) -> None:
        if tag in {"td", "th"}:
            self._in_cell = False
            self._row.append(" ".join("".join(self._cell).split()))
        elif tag == "tr" and self._row:
            self.rows.append(self._row)

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cell.append(data)


def parse_page(path: Path) -> list[Row]:
    """Every `(method, score, std)` triple on the page, in the order it is printed.

    The model column is located from the header row (`Rank | Model | Contact | Link | #Params |
    <metric>`) rather than guessed at. An earlier version took "the last non-numeric cell before
    the score", which silently picked up `#Params` ("N/A") on every row and reported that no page
    listed any method at all -- a parse failure that looked like a finding.
    """
    parser = _TableParser()
    parser.feed(path.read_text(encoding="utf-8", errors="replace"))

    model_column: int | None = None
    rows: list[Row] = []
    for cells in parser.rows:
        lowered = [c.strip().lower() for c in cells]
        if "model" in lowered and "rank" in lowered:
            model_column = lowered.index("model")
            continue
        hits = [(i, m) for i, c in enumerate(cells) if (m := SCORE.match(c)) is not None]
        if not hits:
            continue
        _, match = hits[0]
        name = cells[model_column] if model_column is not None and model_column < len(cells) else ""
        rows.append(Row(method=name, score=float(match.group(1)), std=float(match.group(2))))

    # A page that yields scores but no names means the header moved and the column index is
    # wrong. Failing here beats reporting "no page lists this method" from a broken parse.
    if rows and not any(r.method for r in rows):
        raise ValueError(
            f"{path.name}: parsed {len(rows)} scored rows but no model names -- the table "
            "header changed shape and the model column could not be located"
        )
    return rows


def is_ordered_subsequence(
    small: list[tuple[float, float]], big: list[tuple[float, float]]
) -> bool:
    """Does every value of `small` appear in `big`, in the same relative order?"""
    if not small:
        return False
    iterator = iter(big)
    return all(value in iterator for value in small)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("results/leaderboard_audit.csv"))
    parser.add_argument("--paper", type=Path, default=Path("configs/minimol_table2.yaml"))
    parser.add_argument(
        "--slugs",
        type=Path,
        default=Path("configs/tdc_page_slugs.yaml"),
        help="endpoint -> live page slug, so a page can be matched to its benchmark.",
    )
    parser.add_argument(
        "--tolerance",
        type=float,
        default=0.05,
        help="Absolute disagreement with the paper's own figure that counts as a flag.",
    )
    parser.add_argument(
        "--source-out",
        type=Path,
        default=Path("results/leaderboard_vs_paper.csv"),
    )
    args = parser.parse_args()

    pages = {p.stem: parse_page(p) for p in sorted(args.pages.glob("*.html"))}
    pages = {name: rows for name, rows in pages.items() if rows}
    print(f"{'page':<14}{'rows':>6}")
    for name, rows in pages.items():
        print(f"{name:<14}{len(rows):>6}")

    records: list[dict[str, object]] = []
    names = sorted(pages)
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            va = [r.value for r in pages[a]]
            vb = [r.value for r in pages[b]]
            shared = set(va) & set(vb)
            smaller, larger = (va, vb) if len(va) <= len(vb) else (vb, va)
            subsequence = is_ordered_subsequence(
                [v for v in smaller if v in shared], larger
            ) and len(shared) == len(set(smaller))
            records.append(
                {
                    "page_a": a,
                    "page_b": b,
                    "rows_a": len(va),
                    "rows_b": len(vb),
                    "shared_score_std_pairs": len(shared),
                    "share_of_smaller": len(shared) / max(len(set(smaller)), 1),
                    "smaller_is_ordered_subsequence": subsequence,
                }
            )

    frame = pd.DataFrame(records).sort_values("shared_score_std_pairs", ascending=False)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(args.out, index=False)

    # Two benchmarks on different molecules sharing several (score, std) pairs to three decimals
    # is not something chance produces. Three is already far past coincidence; the threshold is
    # set low deliberately, because a false flag costs one manual look and a miss costs a result.
    flagged = frame[frame.shared_score_std_pairs >= 3]
    print(f"\npairs sharing >= 3 identical (score, std) values: {len(flagged)}")
    if not flagged.empty:
        print(flagged.to_string(index=False))
    print(f"-> {args.out}")

    suspect = _against_the_paper(pages, args)
    return 1 if (not flagged.empty or suspect) else 0


def _against_the_paper(pages: dict[str, list[Row]], args: argparse.Namespace) -> int:
    """Axis 2: each live page's MiniMol entry against MiniMol's own Table 2."""
    import yaml

    paper = yaml.safe_load(args.paper.read_text(encoding="utf-8"))["benchmarks"]
    slugs = yaml.safe_load(args.slugs.read_text(encoding="utf-8"))["slugs"]

    records: list[dict[str, object]] = []
    for endpoint, slug in slugs.items():
        rows = pages.get(slug)
        if not rows or endpoint not in paper:
            continue
        entry = paper[endpoint]
        live = next((r for r in rows if "minimol" in r.method.lower()), None)
        delta = None if live is None else live.score - float(entry["minimol"])
        records.append(
            {
                "endpoint": endpoint,
                "slug": slug,
                "metric": entry["metric"],
                "live_rank1": rows[0].score,
                "paper_sota_jan2024": entry["sota_jan2024"],
                "live_minimol": None if live is None else live.score,
                "paper_minimol": entry["minimol"],
                "delta": delta,
                "flagged": delta is not None and abs(delta) > args.tolerance,
            }
        )

    frame = pd.DataFrame(records)
    args.source_out.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(args.source_out, index=False)
    hits = frame[frame.flagged.fillna(False).astype(bool)]
    missing = frame[frame.live_minimol.isna()]
    print(f"\nlive MiniMol entries disagreeing with the paper by > {args.tolerance}: {len(hits)}")
    if not hits.empty:
        print(hits[["endpoint", "live_minimol", "paper_minimol", "delta"]].to_string(index=False))
    if not missing.empty:
        # The paper reports a MiniMol score for all 22. A page with no MiniMol row is itself a
        # signal -- it is how the Pgp/Bioavailability mix-up shows from this side.
        print(f"pages with no MiniMol row at all: {list(missing.endpoint)}")
    print(f"-> {args.source_out}")
    return len(hits)


if __name__ == "__main__":
    raise SystemExit(main())
