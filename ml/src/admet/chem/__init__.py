"""Druglikeness: computed, never predicted.

``admet.chem.druglikeness`` is never imported by label-producing code. That is structural
enforcement of the no-computed-labels rule (08-REPO-STRUCTURE, module boundaries), not a
convention -- if this module appears in the import graph of anything that produces ``y``, the
2024 failure has been reintroduced.
"""
