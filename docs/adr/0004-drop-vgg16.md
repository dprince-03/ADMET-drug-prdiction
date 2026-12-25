# ADR-0004 — Drop VGG16; small CNN on fingerprints instead

**Status:** Accepted, amended by [ADR-0014](0014-no-third-party-weights.md) · **Date:** 2026-12-23

> **Amendment, 2026-12-25.** Rejecting VGG16 stands. The replacement does not: a CNN over a
> fingerprint reshaped to 32x64 assumes spatial locality that a folded fingerprint does not
> have -- adjacent bits are unrelated hashes. The branch now reads RDKit-rendered 2D
> depictions, which do have spatial structure, with its own stage-1 training on rendered ZINC
> molecules. The descriptor MLP keeps a separate path into fusion. See
> [ADR-0014](0014-no-third-party-weights.md) and [21-STRATEGY](../21-STRATEGY.md) section 5.

## Context

The original CNN branch used VGG16, pretrained on ImageNet, applied to 224×224 rendered images of
molecules. The author asked which is better, VGG16 or a CNN.

The question contains a category error worth recording: **VGG16 is a CNN** — a specific
architecture from 2014, trained on photographs. The real comparison is pretrained-VGG16-on-images
against a small CNN trained from scratch on fingerprints.

## Decision

Drop VGG16 and the image rendering entirely. The CNN branch is three convolutional blocks
(32 → 64 → 128 channels) over the ECFP4 fingerprint reshaped to a 32×64 grid, combined with a
descriptor MLP.

## Rationale

ImageNet features encode the statistics of photographs: edges at natural-image frequencies,
textures, colour gradients, object parts. A line drawing of a molecule on a white background shares
almost none of that structure, so transfer buys nothing. What it costs is 138 million parameters,
a 224×224 rendering step per molecule, and a branch whose capacity dwarfs a 600-row dataset.

The replacement has roughly 200,000 parameters, trains in seconds, needs no rendering step, and
operates on the representation that actually carries chemical signal at this data scale — the same
fingerprint that makes the XGBoost baseline strong.

It also makes the three branches genuinely distinct, which is the only reason to have three: graph
topology, sequence grammar, and substructure-presence statistics. A 1D CNN over SMILES tokens would
have duplicated the LSTM branch.

## Consequences

- No image pipeline, no `Pillow`, no rendered-molecule cache.
- The CNN branch's output dimension is 128 rather than 256, reflecting its supporting role.
- The descriptor MLP sits inside this branch, which is where the baseline's strongest features live
  — expect this branch to matter more than its size suggests.
- Any claim about "transfer learning from ImageNet" disappears from the write-up.

## Alternatives rejected

- **Keep VGG16, fine-tune the last block** — still carries the rendering step and the parameter
  count for no demonstrated benefit.
- **A chemistry-pretrained image model (ImageMol)** — defensible, and genuinely pretrained on
  molecular images, but adds a dependency and a second pretraining story for a supporting branch.
- **1D CNN over SMILES tokens** — duplicates the sequence branch.
