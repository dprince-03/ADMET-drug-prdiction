"""Download, clean, split, serve. The phase this project's quality is decided in.

`ml/server/` must never import anything from here (08-REPO-STRUCTURE, boundary 2): the inference
container ships no training data code.
"""
