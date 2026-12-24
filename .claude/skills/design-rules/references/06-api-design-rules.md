# 06 — API Design Rules

## 1. Principles
- **Consistency over cleverness** — one naming scheme, one envelope, one error format, one pagination style across the whole API.
- **Design the contract first** (OpenAPI / GraphQL schema / proto) and review it before implementation.
- **Backward compatible by default**: add fields, never remove or repurpose them within a version.
- **Secure by default**: authentication on every endpoint unless explicitly public; authorization per resource.

## 2. REST resource design
- Plural nouns, lowercase, kebab-case paths: `/api/v1/invoice-items`.
- Nest one level for ownership (`/projects/{id}/members`); otherwise top-level resource with filters.
- Non-CRUD actions as sub-resource POSTs: `POST /invoices/{id}/send`.
- One JSON casing (`snake_case` or `camelCase`) everywhere; ISO 8601 UTC timestamps; IDs as strings; money as integer minor units + ISO 4217 currency.

## 3. Methods & status codes
GET (safe, idempotent) · POST (create/action) · PUT (replace, idempotent) · PATCH (partial) · DELETE (idempotent).
200 OK · 201 Created (+ Location) · 202 Accepted (async) · 204 No Content · 400 Bad Request · 401 Unauthenticated · 403 Forbidden · 404 Not Found (also for resources the caller may not see) · 409 Conflict · 412 Precondition Failed · 422 Unprocessable · 429 Too Many Requests (+ Retry-After) · 500 · 503.

## 4. Envelopes & errors
- Success: `{ "data": ..., "meta": {...} }`.
- Error: one shape — `{ "error": { "code", "message", "details", "request_id" } }` or **RFC 9457 Problem Details**. Stable machine-readable codes; human messages never leak internals.

## 5. Collections
- Always paginated with a maximum page size. Offset for small admin lists; **cursor/keyset** for large or live datasets.
- Filtering via query params; sorting with an allow-list (`?sort=-created_at`); search via `?q=`.
- Consider sparse fieldsets for heavy resources.

## 6. Versioning & evolution
- Major version in the URL (`/v1`) or a header — pick one. Breaking change = new major.
- Deprecate with `Deprecation` and `Sunset` headers, changelog, and migration guide; monitor old-version traffic before removal.

## 7. Reliability
- `Idempotency-Key` on POSTs that move money or create orders.
- Optimistic concurrency with `ETag`/`If-Match` or a version field.
- Long operations: 202 + job resource; or webhooks on completion.
- Rate limits documented and signalled with headers; consistent 429 behaviour.

## 8. Security
- Tokens in `Authorization` header or secure cookies — never in URLs.
- Validate every input against the schema; reject unknown fields on writes (blocks mass assignment).
- Return only fields the caller needs; object- and property-level authorization (OWASP API1/API3).
- Webhooks: HMAC-signed, timestamped, replay-protected, retried with backoff.

## 9. GraphQL
- Schema designed around client use cases, not tables; nullable by default where failure is possible.
- Relay-style cursor pagination; DataLoader for N+1; depth/complexity limits; persisted queries for public clients; no introspection in production; field-level authorization.

## 10. gRPC / events
- Proto packages versioned (`company.billing.v1`); never reuse or renumber fields; deadlines on every call.
- Event schemas versioned (CloudEvents envelope is a good default); consumers tolerate unknown fields.

## 11. Developer experience
- OpenAPI kept in the repo and updated in the same PR; generated reference docs and typed clients.
- Examples for every endpoint; sandbox credentials; clear changelog.

## Sources
Microsoft REST API Guidelines; Google API Design Guide (AIPs); Zalando RESTful API Guidelines; RFC 9110 (HTTP semantics), RFC 9457 (Problem Details); OWASP API Security Top 10 (2023).
