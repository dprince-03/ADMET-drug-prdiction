// Every response validates against openapi.yaml.
//
// This is the load-bearing test of the whole JavaScript side. With no TypeScript, openapi.yaml
// is the only contract, and a contract nothing checks is a comment.

import { test } from 'node:test';

test('every documented response shape validates against openapi.yaml', () => {
  throw new Error('Not implemented');
});

test('every error code in the spec is reachable from the implementation', () => {
  throw new Error('Not implemented');
});
