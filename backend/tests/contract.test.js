// Every response validates against openapi.yaml.
//
// This is the load-bearing test of the whole JavaScript side. With no TypeScript, openapi.yaml
// is the only contract, and a contract nothing checks is a comment.

//
// Marked `todo` while unimplemented: node:test reports a failing todo test as TODO rather than a
// failure and exits 0, so the pending work stays visible in the output instead of turning main
// permanently red. Drop the flag as each behaviour is implemented.

import { test } from 'node:test';

test('every documented response shape validates against openapi.yaml', { todo: true }, () => {
  throw new Error('Not implemented');
});

test('every error code in the spec is reachable from the implementation', { todo: true }, () => {
  throw new Error('Not implemented');
});
