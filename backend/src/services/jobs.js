// The batch queue. Jobs are rows in Postgres, consumed by worker/index.js.
//
// Partial results are retained and returned as they arrive: a 10,000-row batch that fails at row
// 9,000 should hand back 9,000 answers, not an error.

export async function enqueue(rows, options = {}) {
  throw new Error('Not implemented');
}

export async function getJob(id) {
  throw new Error('Not implemented');
}
