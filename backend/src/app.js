// The Express app: middleware and route mounting only. No listening, no signal handling --
// those live in server.js, so tests can import the app without binding a port.

import express from 'express';

export function createApp() {
  const app = express();
  // Order matters: request id before logging, validation before controllers, error handler last.
  throw new Error('Not implemented');
}
