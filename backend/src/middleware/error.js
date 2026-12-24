// The error handler. Must be mounted last.
//
// Maps internal errors to the documented error codes and never leaks a stack trace, an internal
// hostname or a database message to the client. An unexpected error is logged in full and
// reported as a generic 500 with its request id, so it can be found in the logs without being
// published to the caller.

export function errorHandler(err, req, res, next) {
  throw new Error('Not implemented');
}
