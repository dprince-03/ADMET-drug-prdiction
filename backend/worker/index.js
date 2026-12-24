// The batch worker. Consumes jobs from Postgres and calls the SAME services the API does.
//
// It imports services/, never controllers/ or routes/ -- the worker has no HTTP request to
// shape. That is the practical payoff of keeping logic out of controllers.

import { config } from '../src/config.js';

async function main() {
  throw new Error('Not implemented');
}

main();
