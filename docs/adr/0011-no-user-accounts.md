# ADR-0011 — No user accounts in v1; API keys if gating is needed

**Status:** Accepted · **Date:** 2026-12-24

## Context

The serving layer exposes prediction over HTTP. The reflex question is whether users must register
before using it.

## Decision

v1 ships with **no accounts, no login, no passwords**. Abuse is handled by IP rate limiting; batch
results are reachable by an unguessable job id; API keys are available if the service ever needs
gating for a named collaborator.

## Rationale

Accounts cost password hashing, email verification, reset flows, session or token management, an
account-recovery path and a permanent security surface. The question is what they would buy.

Three things usually justify them, and none applies:

- **Per-user data worth persisting.** There is none. A prediction is deterministic given a model
  version, so the cache *is* the history. A "my predictions" page would show results the user
  could regenerate in a second.
- **Paid tiers or per-person quotas.** Not a product.
- **Confidentiality of submissions.** The only one with force — see below.

API keys cover the realistic gating need at a fraction of the cost: a random token, one table,
revocable, with no password ever stored. A capability link — a UUIDv4 job id that is unguessable
and not enumerable — covers "let me come back to my batch result" without any identity at all.

### The intellectual-property argument

A chemist submitting an unpublished structure is disclosing IP to the server. This is real in this
domain and deserves a real answer rather than a dismissal.

In v1 the answer is honesty rather than machinery: the page states that submitted structures are
stored, a retention period is enforced by a scheduled delete, `DELETE /v1/jobs/{id}` lets a
submitter remove their own results, and application logs record InChIKeys rather than SMILES.

If the tool is ever used with genuinely proprietary compounds, that is the moment accounts,
encryption at rest and a per-user deletion path become necessary — built then, for a reason, not
speculatively now.

## Consequences

- No auth middleware on prediction routes; rate limiting carries the load.
- The job id is a capability. The UI must say plainly: this link is your result, save it.
- No "my jobs" list, and the absence should be visible rather than discovered.
- Adding accounts later is additive — `predictions` and `jobs` gain a nullable `user_id`, and
  existing anonymous rows keep working.
- An unauthenticated prediction endpoint in front of a CPU-bound model is a denial-of-service
  target, so the molecule-count rate limit is load-bearing, not decorative.

## Alternatives rejected

- **Accounts from day one** — weeks of work, a permanent attack surface, nothing per-user to hold.
- **OAuth via Google or GitHub** — cheaper than passwords, but still identity with nothing to
  attach to it, and it adds a third-party dependency to a demo.
- **A shared password on the whole site** — gives the appearance of protection and shares one
  credential among everyone. Worse than nothing.
