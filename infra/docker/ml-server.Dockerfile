# The inference service. Installs the INFERENCE extra, not the full training tree
# (08-REPO-STRUCTURE, boundary 2).
#
# That is not only about image size. If this image lacks Lightning's trainer, Optuna and MLflow,
# then an accidental training import in ml/server/ fails here at startup rather than shipping
# quietly — the boundary is enforced by the container, not by discipline alone.

# TODO: multi-stage. Builder installs with uv; runtime carries the venv and the artefacts only.
# Model artefacts and their cards are mounted or copied in; a checkpoint without its card is
# refused by loader.py.
