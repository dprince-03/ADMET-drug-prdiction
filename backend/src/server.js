// Listen, handle signals, shut down gracefully.
//
// Graceful shutdown is not ceremony here: the batch worker and in-flight predictions hold
// database connections, and dropping them mid-request leaves jobs in a running state that
// nothing will ever finish.

import { createApp } from './app.js';
import { config } from './config.js';

function main() {
  throw new Error('Not implemented');
}

main();
