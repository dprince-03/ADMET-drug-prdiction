// The Express app: middleware and route mounting only. No listening, no signal handling --
// those live in server.js, so tests can import the app without binding a port.
//
// Order of middleware matters: request id before logging, validation before controllers, the
// error handler last. Mounting it anywhere but last means errors from later middleware bypass it.

export function createApp() {
  throw new Error('Not implemented');
}
