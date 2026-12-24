// The resilient client's four behaviours, each tested against the failure it exists for:
// a slow model (timeout), a restarting container (retry), a service that is down (breaker),
// and a burst of traffic at a single-GPU process (semaphore).

import { test } from 'node:test';

test('times out rather than holding the connection open', () => {
  throw new Error('Not implemented');
});

test('retries a transient failure, but not a 4xx', () => {
  throw new Error('Not implemented');
});

test('opens the breaker after repeated failures and fails fast', () => {
  throw new Error('Not implemented');
});

test('bounds concurrency against the inference service', () => {
  throw new Error('Not implemented');
});
