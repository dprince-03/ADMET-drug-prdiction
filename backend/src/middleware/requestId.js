// Attaches a request id, echoed in the response and in every log line for that request.
// Without it, a report of "it failed at about 3pm" is unsearchable.

export function requestId() {
  throw new Error('Not implemented');
}
