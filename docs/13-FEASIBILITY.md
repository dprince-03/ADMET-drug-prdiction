# 13 — Feasibility subsystem

The title promises feasibility alongside ADMET. The 2024 write-up defined it in Chapter 3 as
**synthetic feasibility** — can this molecule actually be made — and assigned it to the RNN via
retrosynthesis. The code never implemented it: the LSTM was used only as a third ADMET branch.
Half the title was promised and never built.

This document specifies the half that was missing. It is an independent subsystem: it shares the
tokeniser regex with the ADMET model and nothing else, so it can be built any time after phase 1,
in parallel, by a different person.

---

## 1. What "feasible" means here

Three different questions hide under the word, and only the third is a learning problem.

| Question | Answer type | How |
|---|---|---|
| Is it drug-like? | Computed | QED, Lipinski violations — RDKit, deterministic |
| Is it roughly easy to make? | Computed | SAscore, 1–10 — RDKit, deterministic |
| **Can it be made, and from what?** | **Learned** | **One-step retrosynthesis on USPTO-50k** |

The first two are arithmetic and are reported, never predicted. The third is the subsystem.

### The trap, stated explicitly

**Do not train a model to predict SAscore.** SAscore is a deterministic formula over fragment
frequencies and molecular complexity. A network given the molecule and asked to reproduce
`sascorer.calculateScore(mol)` is learning a calculator while holding the calculator's input —
precisely the failure that invalidated the 2024 implementation with MolWt, LogP, HBD, HBA and TPSA.
It will score superbly and mean nothing.

Enforced by `ml/tests/test_feasibility_not_sascore.py`: no label in the feasibility pipeline may
originate from `admet.chem.druglikeness`.

---

## 2. The task

**One-step retrosynthesis.** Given a product molecule, predict the reactants that make it.

```
input   CC(=O)Oc1ccccc1C(=O)O                      aspirin
output  CC(=O)OC(C)=O.Oc1ccccc1C(=O)O              acetic anhydride + salicylic acid
```

A sequence-to-sequence problem: product SMILES in, reactant SMILES out, with `.` separating
molecules. This is the one place in the project where ordering genuinely carries the signal and
where neither the GNN nor the CNN substitutes.

---

## 3. Data

| Source | Size | Role |
|---|---|---|
| USPTO-50k | ~50,000 reactions | Primary. The standard retrosynthesis benchmark, with published splits. |
| USPTO-MIT | ~480,000 reactions | Optional scale-up if the small set saturates |
| Building-block catalogue | ~250k–1M molecules | Purchasability check. ZINC in-stock subset, or an eMolecules/Enamine export. |

Stored at `data/uspto/`, gitignored.

### Row format

Reaction SMILES: `reactants>reagents>product`. USPTO-50k ships both atom-mapped and unmapped
variants. **Use the unmapped form** — atom mapping is a supervision signal the model is not
entitled to at inference time, and training on it inflates results.

### Preprocessing

1. Split on `>`; discard the reagent field.
2. Canonicalise both sides with RDKit; drop rows that fail to parse.
3. Drop reactions with more than two reactants (rare, and they dominate the error).
4. Deduplicate by `(canonical_product, canonical_reactants)`.
5. Verify no product appears in both train and test — the same leakage discipline as ADMET.
6. Record drop counts to `data/logs/uspto_drops.csv`.

Use the published split, not a fresh one, so numbers are comparable.

---

## 4. Tokenisation

The same chemistry-aware regex as the ADMET sequence branch, with three additions:

| Token | Purpose |
|---|---|
| `<bos>`, `<eos>` | Decoder start and stop |
| `<pad>` | Padding |
| `.` | Molecule separator — already in the regex, but load-bearing here |

Vocabulary is built from the **training split only** and shared between encoder and decoder.
Expect ~70 symbols. Maximum length 150 tokens on each side covers almost all of USPTO-50k; log and
drop the overflow rather than truncating, since a truncated SMILES is not a molecule.

---

## 5. Model

| Component | Specification |
|---|---|
| Embedding | 256, shared between encoder and decoder |
| Encoder | 3-layer bidirectional LSTM, hidden 512 per direction |
| Decoder | 3-layer LSTM, hidden 512, with Luong general attention over encoder states |
| Bridge | Linear projection of the concatenated final encoder states to the decoder's initial state |
| Output | Linear to vocabulary, softmax |
| Dropout | 0.3 between layers |
| Teacher forcing | 1.0 during training |
| Decoding | Beam search, width 10, length-normalised |
| Parameters | roughly 25–35M |

This is the largest model in the project and the only one that can strain 4 GB of VRAM. Batch size
64 with gradient accumulation to an effective 256 fits comfortably; reduce the batch before
reducing the model.

### Training

| Setting | Value |
|---|---|
| Optimiser | AdamW, lr 1e-3 |
| Scheduler | Inverse square root with 4,000 warmup steps |
| Label smoothing | 0.1 |
| Gradient clipping | 1.0 |
| Max epochs | 100, early stopping on validation top-1 |
| Precision | bf16 mixed |
| Duration | several hours on the local GPU, once |

---

## 6. From prediction to a feasibility verdict

The model emits ten candidate reactant sets. Turning those into a flag:

```
  product SMILES
        │
        ▼
  beam search, width 10
        │
        ▼
  for each candidate:
      parse with RDKit          ─── fails ──►  discard
      canonicalise each fragment
      look up each fragment in the building-block catalogue
        │
        ▼
  any candidate where every fragment is purchasable  ──► feasible
  any candidate parses, none fully purchasable       ──► one step short
  nothing parses                                     ──► unknown
```

Three outcomes, not two. **"Unknown" is a real answer** and must be surfaced as such; collapsing it
into "infeasible" would claim knowledge the model does not have.

> **Amended 2026-12-28 by [ADR-0016](adr/0016-two-way-feasibility-verdict.md): what SHIPS is
> two-way.** The three-way grading below is correct and still returned — but only when a
> building-block catalogue is actually supplied. With none supplied, which is the shipping
> configuration, the verdict is `route_proposed` or `unknown`.
>
> Measured over 4,907 test products: `feasible` fired 9 times (0.18%), and the cause is the
> catalogue rather than the model — **0 of 2,000 ground-truth reactant sets** are wholly in the
> stand-in catalogue, so a *perfect* prediction is bucketed `one_step_short` 2,000 times out of
> 2,000 (`test_a_catalogue_that_misses_the_truth_is_unreachable`). Worse, `one_step_short`'s
> caveat asserted that a fragment "is not a catalogued building block" — a purchasability claim
> nothing had evaluated — and it went to 4,885 of 4,907 products. A dead bucket is useless; a
> mislabelled one is wrong.

| Verdict | Meaning shown to the user |
|---|---|
| `feasible` | A one-step route from purchasable material was found |
| `one_step_short` | A plausible route was found, but its inputs would themselves need making |
| `unknown` | The model produced nothing chemically valid; no conclusion |

---

## 7. Evaluation

| Metric | Definition | Why it is reported |
|---|---|---|
| Top-1 / top-3 / top-5 / top-10 accuracy | Exact match of canonicalised predicted reactants against the recorded reaction | The headline number |
| Invalid SMILES rate | Fraction of beam outputs that fail RDKit parsing | Reveals whether the decoder learned chemistry or learned to emit plausible-looking strings |
| Coverage | Fraction of test products with at least one valid candidate | How often the system can say anything at all |
| Round-trip accuracy | Optional: a forward-reaction model recovers the product from the predicted reactants | Catches predictions that match no recorded reaction but are chemically sound |

The invalid-SMILES rate is the metric people omit. Report it.

### Expectations

Set them honestly in the write-up. Published top-1 accuracy on USPTO-50k for sequence-to-sequence
models sits well below what graph-based and template-based methods achieve, and a from-scratch
LSTM with no pretraining and no data augmentation will land lower still. The deliverable is a
feasibility **flag with a stated accuracy**, not a synthesis planner. A top-1 in the low tens of
percent with a top-10 substantially higher is a normal, reportable result for this setup.

Anything above roughly 60% top-1 should be treated as a leak until the atom-mapping and
train/test-overlap checks have been rerun.

---

## 8. Module layout

```text
ml/src/admet/feasibility/
├─ __init__.py
├─ data.py              # USPTO ingestion, reaction parsing, split verification
├─ tokeniser.py         # shared regex + reaction tokens
├─ vocab.py             # built from train split only
├─ encoder.py           # 3-layer BiLSTM
├─ decoder.py           # 3-layer LSTM + Luong attention
├─ seq2seq.py           # assembled model
├─ beam.py              # beam search, length normalisation
├─ building_blocks.py   # catalogue load, purchasability lookup
├─ scoring.py           # candidates -> feasible / one_step_short / unknown
├─ eval.py              # top-k, invalid rate, coverage, round-trip
└─ lit_module.py        # LightningModule
```

CLI:

```bash
admet feasibility download            # USPTO-50k + building blocks
admet feasibility prepare             # parse, canonicalise, dedupe, verify
admet feasibility train               # the seq2seq
admet feasibility eval                # top-k, invalid rate, coverage
admet feasibility predict "CC(=O)Oc1ccccc1C(=O)O"
```

Results to `ml/results/retro.parquet`.

---

## 9. How it reaches the user

The inference service returns feasibility inside the same profile as ADMET:

```json
"feasibility": {
  "verdict": "feasible",
  "candidates": [
    { "reactants": "CC(=O)OC(C)=O.Oc1ccccc1C(=O)O", "score": -0.84, "all_purchasable": true }
  ],
  "model_top1_accuracy": 0.41,
  "model_version": "retro-v1.0.0"
}
```

`model_top1_accuracy` travels with every response. A feasibility verdict without its accuracy
invites the reader to treat a coin-flip as a fact.

---

## 10. Phase placement

Independent track, startable after phase 1. Its gate: top-k accuracy, invalid-SMILES rate and
coverage all measured and reported, with the three-way verdict wired into the prediction output.

If the track is not built, the project title and abstract must be narrowed to ADMET alone. Shipping
the title without the subsystem is the mistake the 2024 version already made.

---

## Implementation note, 2026-12-25

Built and unit-tested; **not yet trained**, because the ablation grid holds the GPU and the two
jobs would starve each other.

### Data

USPTO-50k from retrosim's distribution (`data_processed.csv`, 50,016 atom-mapped reactions). The
GLN, RetroXpert and Retroformer mirrors all 404 as of this date.

Preprocessing follows §3. Drop counts, written to `data/logs/uspto_drops.csv`:

| Reason | Count |
|---|---:|
| unparseable | 0 |
| product equals reactants | 0 |
| more than 2 reactants | 91 |
| over 150 tokens | 5 |
| duplicate (product, reactants) | 313 |
| **kept** | **49,607** |

Split 39,683 / 4,926 / 4,998.

**The split is keyed on the product, not the reaction id.** USPTO contains the same molecule
reached by different routes, and an id-keyed split separates those across train and test — the
model would then see a test product's answer during training. Keying on the product makes §3
step 5 true by construction, and it is still asserted afterwards so a later change to the rule is
caught here rather than in the results.

Measured, so the claim carries its size: an id-keyed split would have leaked 20 products, 0.4% of
its test set. Small. The fix is free and structural, which is the only reason it was worth making.

### Deviation from §3, recorded rather than hidden

§3 says to use the **published** split so numbers are comparable. This is **our own**. The text
mirrors of the canonical Liu et al. partition all 404, and the one surviving copy (rxn-ebm) ships
as a Python pickle — unpickling a downloaded file executes whatever it contains, so it was not
used.

**Consequence: top-k from this split is not directly comparable with published USPTO-50k
numbers.** `load_uspto`'s docstring carries the warning. Adopting the canonical split is open.

### Model

25.0M parameters at the sizes §5 specifies — shared 256 embedding, 3-layer bidirectional encoder
at 512 per direction, 3-layer attention decoder with Luong general attention and input feeding.

Smoke-trained on the GPU to confirm it learns: 2,000 reactions, 6 epochs, a cut-down 2.4M version
reached validation token accuracy 0.503 against 0.017 chance, loss 2.17 against ln(58) = 4.06.

Three things that would have trained through silently, now tested:

- **Packed sequences in the encoder.** Without them the final state is the state after a run of
  `<pad>`, so a molecule's representation depends on what else was in its batch.
- **Attention masks padding before the softmax.** Zeroing after leaves the weights not summing to
  one, scaling every context vector by how much padding its row carried.
- **Beam search prunes on the same length-normalised score it ranks by.** Pruning on the raw sum
  while ranking normalised discards, mid-search, exactly the longer hypotheses normalisation
  exists to keep. The bias is specific here: unnormalised search prefers one-reactant answers, and
  two-reactant reactions are 71% of USPTO-50k.

### Verdict logic

`score_beam` scans the **whole beam** for a fully purchasable candidate before settling for a
plausible one, per §6. An earlier version judged only the top-scoring valid candidate, which
reported `one_step_short` whenever the best candidate needed further synthesis and the third-best
was sitting in a catalogue.

The building-block catalogue is canonicalised on load. `OCC` and `CCO` are one molecule, and a
textual membership test would call purchasable reactants unavailable, biasing every verdict
towards `one_step_short` by an amount nobody could see.

### Commands

```bash
admet feasibility data                      # parse USPTO-50k
admet feasibility train                     # train the seq2seq
admet feasibility evaluate --checkpoint ... --vocab ...
```

---

## Implementation note, 2026-12-28 — the pre-registration, and two bugs that made §6 and §7 fiction

### The verdict thresholds, pre-registered before any top-k number was seen

§6 above describes three buckets without saying where the lines fall. Declared here **before the
evaluation ran**, in the same shape as the gate criterion — reachable failure, pinned by test
(`test_the_preregistered_unknown_bars_are_pinned`, `test_all_three_buckets_are_reachable_from_real_beams`):

| | Rule |
|---|---|
| **Confidence scale** | `confidence := exp(logprob / length)` ∈ (0, 1] — the geometric-mean per-token probability. Not the raw beam score, which is a mean **log**-probability and always negative. |
| **Beam ranks considered** | 1–10, by confidence descending. `MAX_BEAM_RANK = BEAM_WIDTH`. |
| **`feasible`** | confidence ≥ 0.10, parses under RDKit, **every** fragment in the catalogue. |
| **`one_step_short`** | confidence ≥ 0.10, parses, not wholly catalogued. |
| **`unknown`** | anything else — nothing parses, or nothing clears 0.10. |

**And the bar for the verdict being useful at all**, declared with the thresholds so it cannot be
chosen after the fact:

| `unknown` rate | Consequence |
|---|---|
| ≤ 30% | ships as-is |
| 30–60% | ships **only with the rate displayed next to the verdict** |
| > 60% | does not ship — the product would be mostly saying "I don't know" |

Pinned as `UNKNOWN_RATE_SHIP = 0.30` and `UNKNOWN_RATE_DISCLOSE = 0.60`.

> **Catalogue caveat, also pre-registered.** With `from_zinc_corpus` standing in for a real
> supplier catalogue, the absolute `feasible` rate is **not reportable as purchasability**. It is
> reportable as "wholly within our stand-in catalogue". The ratio between configurations is
> comparable; the level is not.

### Bug 1 — `MIN_CONFIDENCE` was compared against a log-probability

`Beam.score()` returns `logprob / length`: a mean log-probability, **always negative**.
`score_beam` broke out of its loop on `candidate.score < MIN_CONFIDENCE` with
`MIN_CONFIDENCE = 0.1` — a number on a *probability* scale. Every real beam fails that test
immediately, so **a fully purchasable candidate at a realistic beam score returned `unknown`**.

Verified by execution, not by reading: confidence 0.5273 → `feasible` with a catalogue,
`one_step_short` without; a logprob −20.0 beam (confidence 0.0183) → `unknown`. All three buckets
are now reachable and each is pinned.

Why it survived review: **`score_beam` was called from tests only.** Every test fed it a
fabricated score already on a 0–1 scale, so the unit tests and the production path disagreed about
what the number meant and nothing compared them. §7 exactly — the function was correct in
isolation and wrong in the pipeline.

### Bug 2 — the beam search stopped as soon as `width` hypotheses had finished

`beam_search` broke on `len(finished) >= width`. The decoder emits `<eos>` as soon as **one**
reactant looks like a complete answer, so ten short single-fragment hypotheses accumulated within
a few steps and the search stopped there — never exploring past the first reactant.

Measured on the canonical test split, same checkpoint, before and after
(`test_the_search_continues_past_the_first_width_finished_hypotheses`, `test_multi_fragment_hypotheses_remain_reachable`):

| | before | after |
|---|---:|---:|
| top-1 beams containing a `.` | 12% | 65% |
| top-1 exact match | 0.0000 | 0.2917 |
| top-10 exact match | 0.0000 | 0.5833 |
| invalid SMILES rate | 0.650 | 0.160 |

**77% of USPTO-50k targets have two reactants**, so exact match was arithmetically impossible for
three quarters of the split. The model was fine — 94% validation token accuracy — and every
reported number would have been zero.

The irony is worth keeping: `Beam.score` applies length normalisation **precisely** so the search
does not prefer one-reactant answers, and its own docstring says so. The termination condition
defeated it anyway. The ranking was right and the stopping rule threw the answer away.

How it was caught: the §7b fix came first. `feasibility evaluate` previously wrote **no result
file at all** — it printed to stdout and exited 0 — so the command had never been run to
completion and `beam.py`'s stopping rule had never executed against a real decoder. Making the
command write and verify an artefact is what made the zero visible.

### §7b on the evaluation path

Before the fix `admet feasibility evaluate` could report success having established nothing:

- it wrote no file, so there was nothing to inspect afterwards;
- `top_k_accuracy([], [])` returns — verified by running it — `top-1 0.0000 | top-3 0.0000 |
  top-5 0.0000 | top-10 0.0000 | invalid 0.0000 (n=0)` and exits 0. **A perfect validity score for
  decoding nothing.**

Now: `verify_decode` rejects an empty or malformed decode before any metric is computed (no
targets, no beams, a length mismatch, any empty beam, all-blank beams, a beam wider than `width`)
and raises `EmptyDecodeError`, which the CLI turns into exit 1 **writing no file**
(`test_verify_decode_rejects_each_way_a_decode_can_be_hollow`,
`test_an_empty_evaluation_still_produces_a_flawless_looking_metrics_object`). On success the
row is appended and `check_artefacts` confirms it exists and is non-empty.

### What the reader should take from the two bugs together

Both were in code that `ruff`, `mypy` and a passing unit test had all approved. Both were
unreachable by any test that imported a function and checked its return value, because the defect
was in **what the number meant** and **when the loop stopped** — properties that only appear when
something drives the code the way the system does. The repo's §7 question, asked of
`score_beam` and `beam_search`, gives the answer directly: delete either body and nothing would
have failed for weeks.
