# Training image. CUDA base, the full tree, never deployed to serve.
#
# Separate from ml-server.Dockerfile on purpose: the training image is large and carries
# everything, and conflating the two is how training dependencies end up in production.

# TODO: CUDA base matching the pinned torch build. Note torch is capped below 2.16 because
# torch-geometric 2.8.1 calls torch.jit.script at import, which 2.16 removed — see ml/pyproject.toml.
