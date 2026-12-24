// The resilient client for ml/server: timeout, retry, circuit breaker, concurrency semaphore.
//
// Each of those four exists for a specific failure. The timeout stops a slow model from holding
// an Express connection open indefinitely. The retry covers a restarting container. The breaker
// stops hammering a service that is already down. The semaphore bounds concurrency, because the
// inference process is single-GPU and queueing 200 requests at it turns a slow response into
// an out-of-memory crash.
//
// This is the ONLY file that talks to the model service.

export async function infer(smiles, options = {}) {
  throw new Error('Not implemented');
}
