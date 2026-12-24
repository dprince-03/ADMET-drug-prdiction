"""Three featurisers: graph, tokens, fingerprint + descriptors.

Every shape these produce is read from ``configs/featuriser/``. Nothing downstream hardcodes a
dimension, so the phase 1 gate's expectations move with the config rather than drifting from it.
"""
