// Asserts the Node dependency tree contains no model runtime.
//
// The backend never loads a model and never installs Python (ADR-0009). This test is what keeps
// that true under pressure -- the tempting shortcut, the day inference is slow, is to pull a
// model into Node. The boundary holds because a test fails, not because everyone remembers.

import { test } from 'node:test';

const FORBIDDEN = ['onnxruntime-node', 'onnxruntime', '@tensorflow/tfjs-node', 'torch', 'python'];

test('no model runtime appears anywhere in the dependency tree', () => {
  throw new Error('Not implemented');
});
