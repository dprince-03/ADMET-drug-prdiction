"""Synthetic feasibility by one-step retrosynthesis. NOT SAscore regression.

The distinction is the whole point. Training an LSTM to predict ``sascorer`` would be the 2024
failure in a new costume: SAscore is a deterministic function of the molecule, computable in
microseconds from the same input. Instead this subsystem learns a real task -- propose reactants
for a product -- from real reaction data (USPTO-50k), and turns the beam's output into a verdict.

``test_feasibility_not_sascore.py`` enforces it. See docs/13-FEASIBILITY.
"""
