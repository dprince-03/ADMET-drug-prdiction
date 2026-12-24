// Controller: translate an HTTP request into a service call, then shape the response.
// Holds no business logic and touches no database directly.

// Rejects a bare compound name outright (AT-12). A name must go through /v1/resolve and be
// confirmed by the user before any structure reaches the model -- there is no code path from a
// resolved name to a prediction without that confirmation.
export async function postPredict(req, res, next) {
  throw new Error('Not implemented');
}
