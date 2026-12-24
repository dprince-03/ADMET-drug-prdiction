// Asserts the Node dependency tree contains no model runtime.
//
// The backend never loads a model and never installs Python (ADR-0009). This test is what keeps
// that true under pressure -- the tempting shortcut, the day inference is slow, is to pull a
// model into Node. The boundary holds because a test fails, not because everyone remembers.
//
// The forbidden list lives inside the test body until it is implemented, so the scaffold does
// not carry an unused module-level binding:
//   onnxruntime-node, onnxruntime, @tensorflow/tfjs-node, torch, python

//
// Marked `todo` while unimplemented: node:test reports a failing todo test as TODO rather than a
// failure and exits 0, so the pending work stays visible in the output instead of turning main
// permanently red. Drop the flag as each behaviour is implemented.

import { test } from 'node:test';

test('no model runtime appears anywhere in the dependency tree', { todo: true }, () => {
  throw new Error('Not implemented');
});
