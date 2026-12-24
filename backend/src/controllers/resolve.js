// Controller: translate an HTTP request into a service call, then shape the response.
// Holds no business logic and touches no database directly.

// Returns every candidate with its source and confidence. Deliberately does NOT auto-select a
// single match: picking one silently would mean predicting properties for a structure the user
// never saw, and for a brand name that maps to a combination product there is no single right
// answer to pick.
export async function postResolve(req, res, next) {
  throw new Error('Not implemented');
}
