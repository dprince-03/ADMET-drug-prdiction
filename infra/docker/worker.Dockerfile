# The batch worker. Same image contents as the backend, different entrypoint.
#
# It runs worker/index.js and imports services/ directly — no Express, no listening port.

# TODO: share a base layer with backend.Dockerfile rather than duplicating the install.
