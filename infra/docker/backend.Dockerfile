# Node 22, production dependencies only. No Python, no model runtime (ADR-0009).
#
# tests/no-python.test.js asserts the dependency tree stays clean; this image is where that
# claim is cashed.

# TODO: node:22-slim, npm ci --omit=dev, non-root user, HEALTHCHECK against /health.
