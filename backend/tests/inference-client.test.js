// The resilient client's four behaviours, each tested against the failure it exists for:
// a slow model (timeout), a restarting container (retry), a service that is down (breaker),
// and a burst of traffic at a single-GPU process (semaphore).

//
// Marked `todo` while unimplemented: node:test reports a failing todo test as TODO rather than a
// failure and exits 0, so the pending work stays visible in the output instead of turning main
// permanently red. Drop the flag as each behaviour is implemented.

import { test } from 'node:test';

test('times out rather than holding the connection open', { todo: true }, () => {
  throw new Error('Not implemented');
});

test('retries a transient failure, but not a 4xx', { todo: true }, () => {
  throw new Error('Not implemented');
});

test('opens the breaker after repeated failures and fails fast', { todo: true }, () => {
  throw new Error('Not implemented');
});

test('bounds concurrency against the inference service', { todo: true }, () => {
  throw new Error('Not implemented');
});
